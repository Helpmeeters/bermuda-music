"""Per-instance runtime coordinator for Helpmeet: Bermuda Music."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from datetime import datetime
import logging
from typing import Any

from homeassistant.components.media_player import (
    ATTR_MEDIA_VOLUME_LEVEL,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    SERVICE_MEDIA_PAUSE,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import (
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.area_registry import EVENT_AREA_REGISTRY_UPDATED
from homeassistant.helpers.device_registry import EVENT_DEVICE_REGISTRY_UPDATED
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.floor_registry import EVENT_FLOOR_REGISTRY_UPDATED
from homeassistant.helpers.storage import Store

from .const import (
    ATTR_DETAILS_EXPANDED,
    ATTR_MUTED_PLAYERS,
    AWAY_PAUSE_AFTER_TIMEOUT,
    AWAY_PAUSE_IMMEDIATELY,
    AWAY_SILENCE_ALL,
    CONF_AREA_BACKUP_PLAYERS,
    CONF_AWAY_BEHAVIOR,
    CONF_AWAY_TIMEOUT_SECONDS,
    CONF_DWELL_SECONDS,
    CONF_FLOOR_MEDIA_PLAYERS,
    CONF_LOCATION_SENSOR,
    CONF_MEDIA_PLAYERS,
    CONF_NAME,
    CONF_PERSON_ENTITY,
    CONF_RESTORE_VOLUMES_ON_STOP,
    CONF_UNMAPPED_ROOM_BEHAVIOR,
    CONF_VOLUME_RAMP_MS,
    DATA_UI_STORE,
    DEFAULT_AWAY_BEHAVIOR,
    DEFAULT_AWAY_TIMEOUT_SECONDS,
    DEFAULT_DWELL_SECONDS,
    DEFAULT_NAME,
    DEFAULT_RESTORE_VOLUMES_ON_STOP,
    DEFAULT_UNMAPPED_ROOM_BEHAVIOR,
    DEFAULT_VOLUME_RAMP_MS,
    DOMAIN,
    REPAIR_PLAYER_MISSING,
    REPAIR_PLAYER_NO_AREA,
    STORAGE_VERSION,
    UI_STORAGE_KEY,
)
from .room_resolver import RoomResolver, RoomState
from .volume_controller import SpeakerOwnershipRegistry, VolumeController

_LOGGER = logging.getLogger(__name__)


class UiStateStore:
    """Shared Home Assistant Store for per-entry dashboard card UI state."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize UI state store."""
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, UI_STORAGE_KEY)
        self._data: dict[str, dict[str, Any]] | None = None
        self._lock = asyncio.Lock()

    async def _async_ensure_loaded(self) -> dict[str, dict[str, Any]]:
        """Load UI state data from Store if not yet cached."""
        if self._data is None:
            loaded = await self._store.async_load()
            self._data = (
                {str(k): dict(v) for k, v in loaded.items() if isinstance(v, dict)}
                if isinstance(loaded, dict)
                else {}
            )
        return self._data

    async def async_get_details_expanded(self, entry_id: str) -> bool:
        """Return persisted details_expanded flag for entry_id (defaults to True)."""
        async with self._lock:
            data = await self._async_ensure_loaded()
            entry_state = data.get(entry_id)
            if isinstance(entry_state, dict) and isinstance(
                entry_state.get(ATTR_DETAILS_EXPANDED), bool
            ):
                return entry_state[ATTR_DETAILS_EXPANDED]
            return True

    async def async_set_details_expanded(self, entry_id: str, expanded: bool) -> None:
        """Persist details_expanded flag for entry_id."""
        async with self._lock:
            data = await self._async_ensure_loaded()
            entry_state = dict(data.get(entry_id) or {})
            entry_state[ATTR_DETAILS_EXPANDED] = bool(expanded)
            data[entry_id] = entry_state
            await self._store.async_save(data)

    async def async_get_muted_players(self, entry_id: str) -> list[str]:
        """Return persisted muted_players list for entry_id (defaults to [])."""
        async with self._lock:
            data = await self._async_ensure_loaded()
            entry_state = data.get(entry_id)
            if isinstance(entry_state, dict):
                raw = entry_state.get(ATTR_MUTED_PLAYERS)
                if isinstance(raw, list):
                    return [str(eid) for eid in raw if isinstance(eid, str) and eid]
            return []

    async def async_set_muted_players(self, entry_id: str, muted_players: Iterable[str]) -> None:
        """Persist muted_players list for entry_id."""
        async with self._lock:
            data = await self._async_ensure_loaded()
            entry_state = dict(data.get(entry_id) or {})
            entry_state[ATTR_MUTED_PLAYERS] = sorted({str(eid) for eid in muted_players if eid})
            data[entry_id] = entry_state
            await self._store.async_save(data)


class BermudaMusicCoordinator:
    """Coordinate room resolution, grouped-volume control, repairs, and entity updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        ownership: SpeakerOwnershipRegistry,
    ) -> None:
        """Initialize coordinator for a single config entry."""
        self.hass = hass
        self.entry = entry
        config: dict[str, Any] = {**entry.data, **entry.options}

        self._instance_name: str = str(config.get(CONF_NAME) or entry.title or DEFAULT_NAME)
        self._media_players: list[str] = list(config.get(CONF_MEDIA_PLAYERS, []))
        raw_floor_players = config.get(CONF_FLOOR_MEDIA_PLAYERS, {})
        self._floor_media_players: dict[str, list[str]] = (
            {str(fid): list(eids) for fid, eids in raw_floor_players.items() if eids}
            if isinstance(raw_floor_players, dict)
            else {}
        )
        raw_area_backups = config.get(CONF_AREA_BACKUP_PLAYERS, {})
        self._area_backup_players: dict[str, str] = (
            {str(aid): str(eid) for aid, eid in raw_area_backups.items() if eid}
            if isinstance(raw_area_backups, dict)
            else {}
        )
        self._location_sensor: str = str(config[CONF_LOCATION_SENSOR])
        raw_person = config.get(CONF_PERSON_ENTITY)
        self._person_entity: str | None = str(raw_person) if raw_person else None
        self._dwell_seconds: float = float(config.get(CONF_DWELL_SECONDS, DEFAULT_DWELL_SECONDS))
        self._unmapped_room_behavior: str = str(
            config.get(CONF_UNMAPPED_ROOM_BEHAVIOR, DEFAULT_UNMAPPED_ROOM_BEHAVIOR)
        )
        self._away_behavior: str = str(config.get(CONF_AWAY_BEHAVIOR, DEFAULT_AWAY_BEHAVIOR))
        self._away_timeout_seconds: float = float(
            config.get(CONF_AWAY_TIMEOUT_SECONDS, DEFAULT_AWAY_TIMEOUT_SECONDS)
        )
        self._volume_ramp_ms: int = int(config.get(CONF_VOLUME_RAMP_MS, DEFAULT_VOLUME_RAMP_MS))
        self._restore_volumes_on_stop: bool = bool(
            config.get(CONF_RESTORE_VOLUMES_ON_STOP, DEFAULT_RESTORE_VOLUMES_ON_STOP)
        )

        self.room_resolver = RoomResolver(
            hass,
            location_sensor=self._location_sensor,
            person_entity=self._person_entity,
            dwell_seconds=self._dwell_seconds,
            on_room_change=self._handle_room_change,
        )
        self.volume_controller = VolumeController(
            hass,
            entry.entry_id,
            self._media_players,
            ownership,
            volume_ramp_ms=self._volume_ramp_ms,
            restore_volumes_on_stop=self._restore_volumes_on_stop,
            unmapped_room_behavior=self._unmapped_room_behavior,
            floor_media_players=self._floor_media_players,
            area_backup_players=self._area_backup_players,
        )

        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._away_timer_cancel: CALLBACK_TYPE | None = None
        self._started = False
        self._details_expanded: bool = True
        domain_data = hass.data.setdefault(DOMAIN, {})
        ui_store = domain_data.get(DATA_UI_STORE)
        if not isinstance(ui_store, UiStateStore):
            ui_store = UiStateStore(hass)
            domain_data[DATA_UI_STORE] = ui_store
        self._ui_store: UiStateStore = ui_store

    @property
    def details_expanded(self) -> bool:
        """Return whether player details are expanded in the dashboard card."""
        return self._details_expanded

    async def async_set_details_expanded(self, expanded: bool) -> None:
        """Persist details_expanded state and notify listeners immediately."""
        self._details_expanded = bool(expanded)
        await self._ui_store.async_set_details_expanded(
            self.entry.entry_id,
            self._details_expanded,
        )
        self._notify_listeners()

    async def async_set_player_muted(self, player_entity_id: str, muted: bool) -> None:
        """Mute or unmute a managed player, persist state, and notify listeners."""
        await self.volume_controller.async_set_player_muted(player_entity_id, muted)
        await self._ui_store.async_set_muted_players(
            self.entry.entry_id,
            self.volume_controller.muted_players,
        )
        self._notify_listeners()

    @property
    def instance_name(self) -> str:
        """Return the friendly name of this Bermuda Music instance."""
        return self._instance_name

    @property
    def media_players(self) -> list[str]:
        """Return the configured media_player entity_ids."""
        return list(self._media_players)

    @property
    def floor_media_players(self) -> dict[str, list[str]]:
        """Return the configured floor_id -> media_player entity_ids mapping."""
        return {fid: list(eids) for fid, eids in self._floor_media_players.items()}

    @property
    def area_backup_players(self) -> dict[str, str]:
        """Return the configured area_id -> backup media_player entity_id mapping."""
        return dict(self._area_backup_players)

    @property
    def location_sensor(self) -> str:
        """Return the configured location sensor entity_id."""
        return self._location_sensor

    @property
    def person_entity(self) -> str | None:
        """Return the optional person entity_id."""
        return self._person_entity

    @property
    def away_behavior(self) -> str:
        """Return the configured away behavior."""
        return self._away_behavior

    @property
    def away_timeout_seconds(self) -> float:
        """Return the configured away pause timeout in seconds."""
        return self._away_timeout_seconds

    @property
    def room_state(self) -> RoomState:
        """Return the current resolved RoomState."""
        return self.room_resolver.current_state

    def add_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
        """Register an entity listener callback and return an unsubscribe callable."""
        self._listeners.append(update_callback)

        @callback
        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    @callback
    def _notify_listeners(self) -> None:
        """Notify all registered entity listeners of state updates."""
        for update_callback in list(self._listeners):
            update_callback()

    async def async_start(self) -> None:
        """Recover crashed session snapshots, start room resolver, and subscribe listeners."""
        if self._started:
            return
        self._started = True

        self._details_expanded = await self._ui_store.async_get_details_expanded(
            self.entry.entry_id
        )
        muted_players = await self._ui_store.async_get_muted_players(self.entry.entry_id)
        self.volume_controller.set_muted_players(muted_players)
        await self.volume_controller.async_recover_snapshots()
        await self.room_resolver.async_start()

        managed_players = self.volume_controller.all_managed_players
        if managed_players:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass,
                    managed_players,
                    self._handle_player_state_change,
                )
            )
        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_ENTITY_REGISTRY_UPDATED,
                self._handle_registry_updated,
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_DEVICE_REGISTRY_UPDATED,
                self._handle_registry_updated,
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_AREA_REGISTRY_UPDATED,
                self._handle_registry_updated,
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_FLOOR_REGISTRY_UPDATED,
                self._handle_registry_updated,
            )
        )

        await self._async_check_repairs()
        self._notify_listeners()

    async def async_stop(self) -> None:
        """Stop coordinator, cancel timers, unsubscribe listeners, and restore volumes."""
        self._cancel_away_timer()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self.room_resolver.async_stop()
        if self.volume_controller.is_active:
            await self.volume_controller.async_end_session(stop_leader=False)
        self._started = False

    async def async_start_session(
        self,
        *,
        fallback_volume: float | None = None,
    ) -> str | None:
        """Start a grouped playback session in the current resolved room."""
        room_state = self.room_resolver.current_state
        active_area_id = None if room_state.is_away else room_state.area_id
        leader = await self.volume_controller.async_start_session(
            active_area_id,
            fallback_volume=fallback_volume,
        )
        self._notify_listeners()
        return leader

    async def async_end_session(self, *, stop_leader: bool = True) -> None:
        """End the active playback session and cancel any pending away timer."""
        self._cancel_away_timer()
        await self.volume_controller.async_end_session(stop_leader=stop_leader)
        self._notify_listeners()

    @callback
    def _cancel_away_timer(self) -> None:
        """Cancel any scheduled away-pause timeout callback."""
        if self._away_timer_cancel is not None:
            self._away_timer_cancel()
            self._away_timer_cancel = None

    @callback
    def _handle_room_change(self, room_state: RoomState) -> None:
        """React to a committed room or away transition from RoomResolver."""
        if not room_state.is_away:
            self._cancel_away_timer()

        if self.volume_controller.is_active:
            self.entry.async_create_task(
                self.hass,
                self._async_process_room_change(room_state),
                name="bermuda_music_room_change",
            )
        else:
            self._notify_listeners()

    async def _async_process_room_change(self, room_state: RoomState) -> None:
        """Apply room or away transition to an active playback session."""
        if not self.volume_controller.is_active:
            self._notify_listeners()
            return

        if room_state.is_away:
            if self._away_behavior == AWAY_SILENCE_ALL:
                await self.volume_controller.async_transition_to_area(None, is_away=True)
            elif self._away_behavior == AWAY_PAUSE_IMMEDIATELY:
                await self._async_pause_and_end_session()
            elif self._away_behavior == AWAY_PAUSE_AFTER_TIMEOUT:
                if self._away_timeout_seconds <= 0:
                    await self._async_pause_and_end_session()
                else:
                    await self.volume_controller.async_transition_to_area(None, is_away=True)
                    self._schedule_away_pause_timer()
        else:
            await self.volume_controller.async_transition_to_area(
                room_state.area_id,
                is_away=False,
            )

        self._notify_listeners()

    @callback
    def _schedule_away_pause_timer(self) -> None:
        """Schedule away pause + session teardown after away_timeout_seconds."""
        self._cancel_away_timer()

        @callback
        def _on_away_timeout(_now: datetime) -> None:
            self._away_timer_cancel = None
            if self.volume_controller.is_active and self.room_resolver.current_state.is_away:
                self.entry.async_create_task(
                    self.hass,
                    self._async_pause_and_end_session_and_notify(),
                    name="bermuda_music_away_timeout",
                )

        self._away_timer_cancel = async_call_later(
            self.hass,
            self._away_timeout_seconds,
            _on_away_timeout,
        )

    async def _async_pause_and_end_session_and_notify(self) -> None:
        """Pause leader, end session, and notify listeners."""
        await self._async_pause_and_end_session()
        self._notify_listeners()

    async def _async_pause_and_end_session(self) -> None:
        """Pause leader player and end session cleanly without stopping leader."""
        leader = self.volume_controller.leader_player
        if leader is not None and self.volume_controller.is_player_available(leader):
            await self.hass.services.async_call(
                MEDIA_PLAYER_DOMAIN,
                SERVICE_MEDIA_PAUSE,
                {ATTR_ENTITY_ID: leader},
                blocking=True,
            )
        await self.volume_controller.async_end_session(stop_leader=False)

    @callback
    def _handle_player_state_change(self, event: Event[EventStateChangedData]) -> None:
        """React to configured media_player state, availability, and volume updates."""
        entity_id = event.data["entity_id"]
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")

        was_unavailable = old_state is None or old_state.state in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )
        is_unavailable = new_state is None or new_state.state in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )

        if self.volume_controller.is_active:
            if was_unavailable and not is_unavailable:
                self.entry.async_create_task(
                    self.hass,
                    self._async_member_available(entity_id),
                    name="bermuda_music_member_available",
                )
                return

            if (
                not was_unavailable
                and is_unavailable
                and entity_id == self.volume_controller.leader_player
            ):
                self.entry.async_create_task(
                    self.hass,
                    self._async_leader_unavailable(),
                    name="bermuda_music_leader_unavailable",
                )
                return

            if not is_unavailable and new_state is not None:
                new_vol = new_state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL)
                old_vol = (
                    old_state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL)
                    if old_state is not None
                    else None
                )
                if new_vol is not None and new_vol != old_vol:
                    volume = float(new_vol)
                    # Even a change within the normal echo tolerance can be audible.
                    if volume > 0 and entity_id in self.volume_controller.muted_players:
                        self.entry.async_create_task(
                            self.hass,
                            self.volume_controller.async_enforce_player_mute(entity_id),
                            name="bermuda_music_enforce_mute",
                        )
                    else:
                        changed = self.volume_controller.handle_external_volume_change(
                            entity_id, volume
                        )
                        if changed is not None:
                            self._notify_listeners()
                            return

            if entity_id == self.volume_controller.leader_player:
                self._notify_listeners()
        else:
            # While idle, update supported_features preview if player states change
            self._notify_listeners()

        if new_state is None:
            self.entry.async_create_task(
                self.hass,
                self._async_check_repairs(),
                name="bermuda_music_repair_check",
            )

    async def _async_member_available(self, entity_id: str) -> None:
        """Handle a member coming back online mid-session."""
        await self.volume_controller.async_handle_member_available(entity_id)
        self._notify_listeners()

    async def _async_leader_unavailable(self) -> None:
        """Handle leader failover mid-session."""
        await self.volume_controller.async_handle_leader_unavailable()
        self._notify_listeners()

    @callback
    def _handle_registry_updated(self, event: Event[Any]) -> None:
        """Re-check repair issues and re-route audio if a player, area, or floor changed."""
        managed = self.volume_controller.all_managed_players
        if event.event_type == EVENT_ENTITY_REGISTRY_UPDATED:
            entity_id = event.data.get("entity_id")
            old_entity_id = event.data.get("old_entity_id")
            if entity_id not in managed and old_entity_id not in managed:
                return
        elif event.event_type == EVENT_DEVICE_REGISTRY_UPDATED:
            device_id = event.data.get("device_id")
            changes = event.data.get("changes", {})
            ent_reg = er.async_get(self.hass)
            linked_to_player = any(
                (reg_entry := ent_reg.async_get(eid)) is not None
                and reg_entry.device_id == device_id
                for eid in managed
            )
            if not linked_to_player and "area_id" not in changes:
                return

        self.entry.async_create_task(
            self.hass,
            self._async_handle_registry_change(),
            name="bermuda_music_registry_update",
        )

    async def _async_handle_registry_change(self) -> None:
        """Run repair checks and re-evaluate routing on registry changes."""
        await self._async_check_repairs()
        if self.volume_controller.is_active and not self.room_resolver.current_state.is_away:
            await self.volume_controller.async_transition_to_area(
                self.room_resolver.current_state.area_id,
                is_away=False,
            )
        self._notify_listeners()

    async def _async_check_repairs(self) -> None:
        """Create or clear Home Assistant Repair issues for missing/unassigned players."""
        missing, unassigned = self.volume_controller.get_missing_and_unassigned_players()
        missing_set = set(missing)
        unassigned_set = set(unassigned)

        active_issues: set[str] = set()
        for entity_id in self.volume_controller.all_managed_players:
            missing_issue_id = f"{REPAIR_PLAYER_MISSING}_{self.entry.entry_id}_{entity_id}"
            no_area_issue_id = f"{REPAIR_PLAYER_NO_AREA}_{self.entry.entry_id}_{entity_id}"

            if entity_id in missing_set:
                active_issues.add(missing_issue_id)
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    missing_issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=REPAIR_PLAYER_MISSING,
                    translation_placeholders={
                        "player": entity_id,
                        "instance": self._instance_name,
                    },
                )
                ir.async_delete_issue(self.hass, DOMAIN, no_area_issue_id)
            elif entity_id in unassigned_set:
                active_issues.add(no_area_issue_id)
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    no_area_issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=REPAIR_PLAYER_NO_AREA,
                    translation_placeholders={
                        "player": entity_id,
                        "instance": self._instance_name,
                    },
                )
                ir.async_delete_issue(self.hass, DOMAIN, missing_issue_id)
            else:
                ir.async_delete_issue(self.hass, DOMAIN, missing_issue_id)
                ir.async_delete_issue(self.hass, DOMAIN, no_area_issue_id)

        # Clean up any stale issues from previously configured players for this entry
        issue_reg = ir.async_get(self.hass)
        prefixes = (
            f"{REPAIR_PLAYER_MISSING}_{self.entry.entry_id}_",
            f"{REPAIR_PLAYER_NO_AREA}_{self.entry.entry_id}_",
        )
        for domain, issue_id in list(issue_reg.issues):
            if domain == DOMAIN and issue_id.startswith(prefixes) and issue_id not in active_issues:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
