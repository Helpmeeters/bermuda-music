"""Grouped-volume playback engine, area mapping, ramping, and echo suppression."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
import contextlib
from dataclasses import dataclass
import logging
import math
import time
from typing import Any

from homeassistant.components.media_player import (
    ATTR_GROUP_MEMBERS,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    SERVICE_JOIN,
    SERVICE_MEDIA_STOP,
    SERVICE_UNJOIN,
    SERVICE_VOLUME_MUTE,
    SERVICE_VOLUME_SET,
    MediaPlayerEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.helpers.storage import Store

from .const import (
    DEFAULT_RESTORE_VOLUMES_ON_STOP,
    DEFAULT_UNMAPPED_ROOM_BEHAVIOR,
    DEFAULT_VOLUME_LEVEL,
    DEFAULT_VOLUME_RAMP_MS,
    ECHO_SUPPRESSION_SECONDS,
    ECHO_VOLUME_TOLERANCE,
    RAMP_STEP_INTERVAL_S,
    ROLE_AREA,
    ROLE_BACKUP,
    ROLE_FLOOR,
    ROLE_INACTIVE,
    STORAGE_KEY_PREFIX,
    STORAGE_VERSION,
    UNMAPPED_KEEP_LAST,
    UNMAPPED_SILENCE_ALL,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class PlayerSnapshot:
    """Pre-session volume and mute state for a member media player."""

    volume_level: float | None = None
    is_volume_muted: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize snapshot for Store persistence."""
        return {
            "volume_level": self.volume_level,
            "is_volume_muted": self.is_volume_muted,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PlayerSnapshot:
        """Deserialize snapshot from Store persistence."""
        raw_vol = data.get("volume_level")
        raw_muted = data.get("is_volume_muted")
        return cls(
            volume_level=float(raw_vol) if raw_vol is not None else None,
            is_volume_muted=bool(raw_muted) if raw_muted is not None else None,
        )


class SpeakerOwnershipRegistry:
    """Tracks which config entry owns each speaker entity_id."""

    def __init__(self) -> None:
        self._owners: dict[str, str] = {}

    def claim(self, entry_id: str, entity_ids: Iterable[str]) -> list[str]:
        """Claim unowned or already-owned-by-same-entry speakers."""
        claimed: list[str] = []
        seen: set[str] = set()
        for entity_id in entity_ids:
            if entity_id in seen:
                continue
            seen.add(entity_id)
            owner = self._owners.get(entity_id)
            if owner is None or owner == entry_id:
                self._owners[entity_id] = entry_id
                claimed.append(entity_id)
        return claimed

    def release(self, entry_id: str, entity_ids: Iterable[str] | None = None) -> None:
        """Release speakers owned by entry_id."""
        if entity_ids is None:
            to_remove = [eid for eid, owner in self._owners.items() if owner == entry_id]
        else:
            to_remove = [eid for eid in entity_ids if self._owners.get(eid) == entry_id]
        for entity_id in to_remove:
            del self._owners[entity_id]

    def owner_of(self, entity_id: str) -> str | None:
        """Return the entry_id currently owning entity_id, or None."""
        return self._owners.get(entity_id)

    def is_owned_by_other(self, entry_id: str, entity_id: str) -> bool:
        """Return True if entity_id is owned by a different entry_id."""
        owner = self._owners.get(entity_id)
        return owner is not None and owner != entry_id


class VolumeController:
    """Manages grouped playback, volume routing, ramping, and snapshot persistence."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        media_players: list[str],
        ownership: SpeakerOwnershipRegistry,
        *,
        volume_ramp_ms: int = DEFAULT_VOLUME_RAMP_MS,
        restore_volumes_on_stop: bool = DEFAULT_RESTORE_VOLUMES_ON_STOP,
        unmapped_room_behavior: str = DEFAULT_UNMAPPED_ROOM_BEHAVIOR,
        floor_media_players: dict[str, list[str]] | None = None,
        area_backup_players: dict[str, str] | None = None,
    ) -> None:
        self._hass = hass
        self._entry_id = entry_id
        self._media_players = list(media_players)
        self._ownership = ownership
        self._volume_ramp_ms = volume_ramp_ms
        self._restore_volumes_on_stop = restore_volumes_on_stop
        self._unmapped_room_behavior = unmapped_room_behavior
        self._floor_media_players: dict[str, list[str]] = {
            str(fid): list(eids) for fid, eids in (floor_media_players or {}).items() if eids
        }
        self._area_backup_players: dict[str, str] = {
            str(aid): str(eid) for aid, eid in (area_backup_players or {}).items() if eid
        }

        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            f"{STORAGE_KEY_PREFIX}_{entry_id}",
        )

        self._is_active = False
        self._leader_player: str | None = None
        self._active_players: list[str] = []
        self._grouped_players: list[str] = []
        self._current_area_id: str | None = None
        self._current_volume: float = DEFAULT_VOLUME_LEVEL
        self._remembered_volumes: dict[str, float] = {}
        self._muted_players: set[str] = set()
        self._snapshots: dict[str, PlayerSnapshot] = {}
        self._echo_suppression: dict[str, tuple[float, float]] = {}
        self._ramp_task: asyncio.Task[None] | None = None
        self._ramping_down: set[str] = set()

    @property
    def is_active(self) -> bool:
        """Return whether a playback session is currently active."""
        return self._is_active

    @property
    def leader_player(self) -> str | None:
        """Return the current group leader entity_id."""
        return self._leader_player

    @property
    def active_players(self) -> list[str]:
        """Return the list of currently audible player entity_ids."""
        return list(self._active_players)

    @property
    def grouped_players(self) -> list[str]:
        """Return the list of players in the active speaker group."""
        return list(self._grouped_players)

    @property
    def current_area_id(self) -> str | None:
        """Return the currently active Home Assistant area_id."""
        return self._current_area_id

    @property
    def current_volume(self) -> float:
        """Return the current virtual player volume level."""
        return self._current_volume

    @property
    def remembered_volumes(self) -> dict[str, float]:
        """Return a copy of the per-area remembered volume map."""
        return dict(self._remembered_volumes)

    @property
    def muted_players(self) -> set[str]:
        """Return a copy of the per-player muted entity_id set."""
        return set(self._muted_players)

    def set_muted_players(self, players: Iterable[str]) -> None:
        """Replace the set of muted player entity_ids."""
        self._muted_players = {str(player) for player in players if player}

    @property
    def all_managed_players(self) -> list[str]:
        """Return deduplicated ordered list of standard and floor media players."""
        seen: set[str] = set()
        managed: list[str] = []
        for entity_id in self._media_players:
            if entity_id not in seen:
                seen.add(entity_id)
                managed.append(entity_id)
        for entity_ids in self._floor_media_players.values():
            for entity_id in entity_ids:
                if entity_id not in seen:
                    seen.add(entity_id)
                    managed.append(entity_id)
        return managed

    def set_remembered_volumes(self, volumes: dict[str, float]) -> None:
        """Replace remembered per-area volumes (e.g. from RestoreEntity)."""
        self._remembered_volumes = {area_id: _clamp_volume(vol) for area_id, vol in volumes.items()}

    def update_options(
        self,
        *,
        media_players: list[str] | None = None,
        volume_ramp_ms: int | None = None,
        restore_volumes_on_stop: bool | None = None,
        unmapped_room_behavior: str | None = None,
        floor_media_players: dict[str, list[str]] | None = None,
        area_backup_players: dict[str, str] | None = None,
    ) -> None:
        """Update configurable controller options."""
        if media_players is not None:
            self._media_players = list(media_players)
        if volume_ramp_ms is not None:
            self._volume_ramp_ms = volume_ramp_ms
        if restore_volumes_on_stop is not None:
            self._restore_volumes_on_stop = restore_volumes_on_stop
        if unmapped_room_behavior is not None:
            self._unmapped_room_behavior = unmapped_room_behavior
        if floor_media_players is not None:
            self._floor_media_players = {
                str(fid): list(eids) for fid, eids in floor_media_players.items() if eids
            }
        if area_backup_players is not None:
            self._area_backup_players = {
                str(aid): str(eid) for aid, eid in area_backup_players.items() if eid
            }

    # ------------------------------------------------------------------
    # Area, floor & registry resolution
    # ------------------------------------------------------------------

    def resolve_player_area(self, entity_id: str) -> str | None:
        """Resolve a media player's area_id via entity registry, falling back to device."""
        ent_reg = er.async_get(self._hass)
        entry = ent_reg.async_get(entity_id)
        if entry is None:
            return None
        if entry.area_id is not None:
            return entry.area_id
        if entry.device_id is not None:
            dev_reg = dr.async_get(self._hass)
            device = dev_reg.async_get(entry.device_id)
            if device is not None:
                return device.area_id
        return None

    def resolve_player_areas(self) -> dict[str, list[str]]:
        """Map each resolved area_id to its configured media_player entity_ids."""
        mapping: dict[str, list[str]] = {}
        for entity_id in self._media_players:
            area_id = self.resolve_player_area(entity_id)
            if area_id is not None:
                mapping.setdefault(area_id, []).append(entity_id)
        return mapping

    def resolve_area_floor(self, area_id: str | None) -> tuple[str | None, str | None]:
        """Resolve an area_id to its (floor_id, floor_name)."""
        if area_id is None:
            return (None, None)
        area = ar.async_get(self._hass).async_get_area(area_id)
        if area is None or area.floor_id is None:
            return (None, None)
        floor = fr.async_get(self._hass).async_get_floor(area.floor_id)
        if floor is None:
            return (area.floor_id, None)
        return (area.floor_id, floor.name)

    def resolve_target_players_with_roles(self, area_id: str | None) -> dict[str, str]:
        """Return target entity_id -> role mapping for area_id."""
        if area_id is None:
            return {}
        roles: dict[str, str] = {}
        for entity_id in self._media_players:
            if self.resolve_player_area(entity_id) == area_id:
                roles[entity_id] = ROLE_AREA

        if not roles:
            backup = self._area_backup_players.get(area_id)
            if backup and backup in self._media_players:
                roles[backup] = ROLE_BACKUP

        floor_id, _ = self.resolve_area_floor(area_id)
        if floor_id:
            for entity_id in self._floor_media_players.get(floor_id, []):
                if entity_id not in roles:
                    roles[entity_id] = ROLE_FLOOR

        return roles

    def get_players_in_area(self, area_id: str | None) -> list[str]:
        """Return target media_players (area, backup, and floor) for area_id."""
        return list(self.resolve_target_players_with_roles(area_id).keys())

    def get_missing_and_unassigned_players(self) -> tuple[list[str], list[str]]:
        """Return (missing_entity_ids, unassigned_area_entity_ids) for Repair checks."""
        ent_reg = er.async_get(self._hass)
        standard_players = set(self._media_players)
        missing: list[str] = []
        unassigned: list[str] = []
        for entity_id in self.all_managed_players:
            reg_entry = ent_reg.async_get(entity_id)
            state = self._hass.states.get(entity_id)
            if reg_entry is None and state is None:
                missing.append(entity_id)
            elif entity_id in standard_players and self.resolve_player_area(entity_id) is None:
                unassigned.append(entity_id)
        return missing, unassigned

    def compute_room_allocations(
        self,
        area_id: str | None,
        *,
        is_away: bool = False,
    ) -> list[dict[str, Any]]:
        """Compute live or projected speaker volume allocations for all managed players."""
        if is_away:
            roles: dict[str, str] = {}
        else:
            roles = self.resolve_target_players_with_roles(area_id)

        if (
            not is_away
            and not roles
            and self._unmapped_room_behavior == UNMAPPED_KEEP_LAST
            and self._is_active
            and self._active_players
        ):
            last_roles = self.resolve_target_players_with_roles(self._current_area_id)
            roles = {
                entity_id: last_roles.get(entity_id, ROLE_AREA)
                for entity_id in self._active_players
            }

        target_vol = (
            self._remembered_volumes.get(area_id, self._current_volume)
            if area_id
            else self._current_volume
        )

        area_reg = ar.async_get(self._hass)
        floor_reg = fr.async_get(self._hass)
        allocations: list[dict[str, Any]] = []

        for entity_id in self.all_managed_players:
            state = self._hass.states.get(entity_id)
            friendly_name = (state.attributes.get("friendly_name") if state else None) or entity_id
            available = self.is_player_available(entity_id)
            p_area_id = self.resolve_player_area(entity_id)
            p_area = area_reg.async_get_area(p_area_id) if p_area_id else None
            p_floor_ids = [
                fid for fid, eids in self._floor_media_players.items() if entity_id in eids
            ]
            p_floor_names = [
                floor.name
                for fid in p_floor_ids
                if (floor := floor_reg.async_get_floor(fid)) is not None
            ]
            role = roles.get(entity_id, ROLE_INACTIVE)
            is_muted = entity_id in self._muted_players
            will_play = available and role != ROLE_INACTIVE and not is_muted
            is_active = self._is_active and entity_id in self._active_players and not is_muted
            alloc_target_vol = round(float(target_vol), 3) if will_play else 0.0
            live_vol = state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL) if state else None
            current_vol = (
                round(float(live_vol), 3)
                if isinstance(live_vol, (int, float)) and not isinstance(live_vol, bool)
                else None
            )

            allocations.append(
                {
                    "entity_id": entity_id,
                    "name": friendly_name,
                    "area_id": p_area_id,
                    "area_name": p_area.name if p_area else None,
                    "floor_ids": p_floor_ids,
                    "floor_names": p_floor_names,
                    "role": role,
                    "will_play": will_play,
                    "target_volume": alloc_target_vol,
                    "current_volume": current_vol,
                    "available": available,
                    "is_active": is_active,
                    "muted": is_muted,
                }
            )

        return allocations

    def is_player_available(self, entity_id: str) -> bool:
        """Return True if entity_id exists and is not unavailable/unknown."""
        state = self._hass.states.get(entity_id)
        return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    def is_player_groupable(self, entity_id: str) -> bool:
        """Return True if entity_id supports MediaPlayerEntityFeature.GROUPING."""
        state = self._hass.states.get(entity_id)
        if state is None:
            return False
        features = state.attributes.get(ATTR_SUPPORTED_FEATURES, 0)
        try:
            return bool(int(features) & MediaPlayerEntityFeature.GROUPING)
        except TypeError, ValueError:
            return False

    # ------------------------------------------------------------------
    # Crash recovery persistence
    # ------------------------------------------------------------------

    async def async_recover_snapshots(self) -> bool:
        """Restore persisted snapshots from an unclean shutdown and clear store."""
        data = await self._store.async_load()
        if not isinstance(data, dict):
            return False

        raw_snapshots = data.get("snapshots")
        if not isinstance(raw_snapshots, dict) or not raw_snapshots:
            await self._async_clear_snapshots()
            return False

        if self._restore_volumes_on_stop:
            for entity_id, raw_snap in raw_snapshots.items():
                if not isinstance(raw_snap, Mapping):
                    continue
                if not self.is_player_available(entity_id):
                    continue
                snapshot = PlayerSnapshot.from_dict(raw_snap)
                await self._async_restore_player_snapshot(entity_id, snapshot)

        await self._async_clear_snapshots()
        return True

    # ------------------------------------------------------------------
    # Session lifecycle
    # ------------------------------------------------------------------

    async def async_start_session(
        self,
        active_area_id: str | None,
        *,
        fallback_volume: float | None = None,
    ) -> str | None:
        """Start a grouped playback session and route initial volumes."""
        await self._cancel_ramp()

        available = [
            entity_id
            for entity_id in self.all_managed_players
            if self.is_player_available(entity_id)
            and not self._ownership.is_owned_by_other(self._entry_id, entity_id)
        ]
        if not available:
            return None

        claimed = self._ownership.claim(self._entry_id, available)
        if not claimed:
            return None

        self._snapshots.clear()
        for entity_id in claimed:
            self._snapshots[entity_id] = self._capture_snapshot(entity_id)
        await self._async_save_snapshots()

        claimed_set = set(claimed)
        active = [
            entity_id
            for entity_id in self.get_players_in_area(active_area_id)
            if entity_id in claimed_set and entity_id not in self._muted_players
        ]
        leader = active[0] if active else claimed[0]

        joined_members: list[str] = []
        if self.is_player_groupable(leader):
            members = [
                entity_id
                for entity_id in claimed
                if entity_id != leader and self.is_player_groupable(entity_id)
            ]
            if members:
                await self._async_join_members(leader, members)
                joined_members = members

        target_volume = self._resolve_initial_volume(
            active_area_id=active_area_id,
            active_players=active,
            leader=leader,
            fallback_volume=fallback_volume,
        )

        non_active = [entity_id for entity_id in claimed if entity_id not in active]
        volume_tasks = [self._async_set_volume(entity_id, 0.0) for entity_id in non_active]
        for entity_id in active:
            if self._is_player_muted(entity_id):
                volume_tasks.append(self._async_set_mute(entity_id, False))
            volume_tasks.append(self._async_set_volume(entity_id, target_volume))
        if volume_tasks:
            await asyncio.gather(*volume_tasks)

        self._is_active = True
        self._leader_player = leader
        self._grouped_players = [leader, *joined_members]
        self._active_players = active
        self._current_area_id = active_area_id
        self._current_volume = target_volume
        self._ramping_down.clear()
        return leader

    async def async_transition_to_area(
        self,
        area_id: str | None,
        *,
        is_away: bool = False,
    ) -> list[str]:
        """Transition audible playback to area_id (or silence on away/unmapped)."""
        if not self._is_active:
            return []

        await self._cancel_ramp()
        await self._async_verify_group_membership()
        await self._async_enforce_mutes()

        if is_away:
            leaving = self._collect_leaving_players(target_players=[])
            self._active_players = []
            self._current_area_id = None
            await self._async_ramp_volumes(entering=[], leaving=leaving, target_volume=0.0)
            return []

        raw_targets = [
            entity_id
            for entity_id in self.get_players_in_area(area_id)
            if self.is_player_available(entity_id)
            and not self._ownership.is_owned_by_other(self._entry_id, entity_id)
        ]

        if not raw_targets:
            if self._unmapped_room_behavior == UNMAPPED_KEEP_LAST:
                return list(self._active_players)
            if self._unmapped_room_behavior == UNMAPPED_SILENCE_ALL:
                leaving = self._collect_leaving_players(target_players=[])
                self._active_players = []
                self._current_area_id = area_id
                await self._async_ramp_volumes(entering=[], leaving=leaving, target_volume=0.0)
                return []
            return list(self._active_players)

        self._ownership.claim(self._entry_id, raw_targets)
        target_players = [
            entity_id for entity_id in raw_targets if entity_id not in self._muted_players
        ]

        target_volume = (
            self._remembered_volumes.get(area_id, self._current_volume)
            if area_id is not None
            else self._current_volume
        )

        prev_active = list(self._active_players)
        prev_volume = self._current_volume
        entering = [entity_id for entity_id in target_players if entity_id not in prev_active]
        continuing = [entity_id for entity_id in target_players if entity_id in prev_active]
        leaving = self._collect_leaving_players(target_players=target_players)

        self._active_players = target_players
        self._current_area_id = area_id
        self._current_volume = target_volume

        if entering or leaving:
            await self._async_ramp_volumes(
                entering=entering,
                leaving=leaving,
                target_volume=target_volume,
            )

        if continuing and abs(target_volume - prev_volume) > 1e-6:
            tasks = [
                self._async_set_volume(entity_id, target_volume)
                for entity_id in continuing
                if self.is_player_available(entity_id)
            ]
            if tasks:
                await asyncio.gather(*tasks)

        return list(self._active_players)

    async def async_set_active_volume(self, volume_level: float) -> None:
        """Set volume on currently active players and remember it for current area."""
        clamped = _clamp_volume(volume_level)
        self._current_volume = clamped
        if self._current_area_id is not None:
            self._remembered_volumes[self._current_area_id] = clamped

        tasks = [
            self._async_set_volume(entity_id, clamped)
            for entity_id in self._active_players
            if self.is_player_available(entity_id)
        ]
        if tasks:
            await asyncio.gather(*tasks)

    async def async_set_active_mute(self, is_muted: bool) -> None:
        """Set mute state on currently active players."""
        tasks = [
            self._async_set_mute(entity_id, is_muted)
            for entity_id in self._active_players
            if self.is_player_available(entity_id)
        ]
        if tasks:
            await asyncio.gather(*tasks)

    async def async_set_player_muted(self, player_entity_id: str, muted: bool) -> None:
        """Mute or unmute a managed player and apply active audio routing if needed."""
        if muted:
            self._muted_players.add(player_entity_id)
            if player_entity_id in self._active_players:
                self._active_players.remove(player_entity_id)
            await self.async_enforce_player_mute(player_entity_id)
            return

        self._muted_players.discard(player_entity_id)
        if (
            not self._is_active
            or player_entity_id not in self.all_managed_players
            or not self.is_player_available(player_entity_id)
            or self._current_area_id is None
            or self._ownership.is_owned_by_other(self._entry_id, player_entity_id)
        ):
            return

        target_roles = self.resolve_target_players_with_roles(self._current_area_id)
        if player_entity_id not in target_roles:
            return

        await self._cancel_ramp()
        self._ownership.claim(self._entry_id, [player_entity_id])
        if player_entity_id not in self._active_players:
            self._active_players.append(player_entity_id)

        target_volume = self._remembered_volumes.get(
            self._current_area_id,
            self._current_volume,
        )
        await self._async_ramp_volumes(
            entering=[player_entity_id],
            leaving=[],
            target_volume=target_volume,
        )

    async def async_enforce_player_mute(self, entity_id: str) -> None:
        """Recheck session ownership and mute intent when a correction runs."""
        if (
            self._is_active
            and entity_id in self._muted_players
            and self._ownership.owner_of(entity_id) == self._entry_id
            and self.is_player_available(entity_id)
        ):
            await self._async_set_volume(entity_id, 0.0)

    async def _async_enforce_mutes(self) -> None:
        """Grouping can restore volume before the player's reported state catches up."""
        if self._muted_players:
            await asyncio.gather(
                *(self.async_enforce_player_mute(eid) for eid in self._muted_players)
            )

    def handle_external_volume_change(
        self,
        entity_id: str,
        new_volume: float,
    ) -> float | None:
        """Filter out echo from our own writes; record external changes on active players."""
        echo = self._echo_suppression.get(entity_id)
        if echo is not None:
            expected, expiry = echo
            if time.monotonic() <= expiry:
                if abs(new_volume - expected) <= ECHO_VOLUME_TOLERANCE:
                    return None
            else:
                self._echo_suppression.pop(entity_id, None)

        if not self._is_active or entity_id not in self._active_players:
            return None

        clamped = _clamp_volume(new_volume)
        self._current_volume = clamped
        if self._current_area_id is not None:
            self._remembered_volumes[self._current_area_id] = clamped
        return clamped

    async def async_handle_member_available(self, entity_id: str) -> None:
        """Re-join a configured member that became available mid-session."""
        if not self._is_active or entity_id not in self.all_managed_players:
            return
        if not self.is_player_available(entity_id):
            return
        if self._ownership.is_owned_by_other(self._entry_id, entity_id):
            return

        self._ownership.claim(self._entry_id, [entity_id])

        if entity_id not in self._snapshots:
            self._snapshots[entity_id] = self._capture_snapshot(entity_id)
            await self._async_save_snapshots()

        leader = self._leader_player
        if (
            leader is not None
            and entity_id != leader
            and self.is_player_available(leader)
            and self.is_player_groupable(leader)
            and self.is_player_groupable(entity_id)
        ):
            await self._async_join_members(leader, [entity_id])
            if entity_id not in self._grouped_players:
                self._grouped_players.append(entity_id)

        await self._async_enforce_mutes()
        if entity_id in self._muted_players:
            return

        target_players = self.get_players_in_area(self._current_area_id)
        if self._current_area_id is not None and entity_id in target_players:
            if entity_id not in self._active_players:
                self._active_players.append(entity_id)
            if self._is_player_muted(entity_id):
                await self._async_set_mute(entity_id, False)
            await self._async_set_volume(entity_id, self._current_volume)
        else:
            await self._async_set_volume(entity_id, 0.0)

    async def async_handle_leader_unavailable(self) -> str | None:
        """Elect a new leader and rebuild the group when the leader goes unavailable."""
        if not self._is_active:
            return None

        old_leader = self._leader_player
        remaining = [
            entity_id
            for entity_id in self.all_managed_players
            if entity_id != old_leader
            and self.is_player_available(entity_id)
            and not self._ownership.is_owned_by_other(self._entry_id, entity_id)
        ]
        if not remaining:
            await self.async_end_session(stop_leader=False)
            return None

        current_targets = set(self.get_players_in_area(self._current_area_id))
        in_current_area = [
            entity_id
            for entity_id in remaining
            if self._current_area_id is not None and entity_id in current_targets
        ]
        new_leader = in_current_area[0] if in_current_area else remaining[0]
        self._ownership.claim(self._entry_id, remaining)

        new_grouped = [new_leader]
        if self.is_player_groupable(new_leader):
            members = [
                entity_id
                for entity_id in remaining
                if entity_id != new_leader and self.is_player_groupable(entity_id)
            ]
            if members:
                await self._async_join_members(new_leader, members)
                new_grouped.extend(members)

        self._leader_player = new_leader
        self._grouped_players = new_grouped
        self._active_players = [
            entity_id
            for entity_id in self._active_players
            if entity_id != old_leader and self.is_player_available(entity_id)
        ]
        await self._async_enforce_mutes()
        return new_leader

    async def async_end_session(self, *, stop_leader: bool = True) -> None:
        """Stop playback, unjoin group, restore snapshots, and release ownership."""
        await self._cancel_ramp()

        leader = self._leader_player
        if stop_leader and leader is not None and self.is_player_available(leader):
            await self._hass.services.async_call(
                MEDIA_PLAYER_DOMAIN,
                SERVICE_MEDIA_STOP,
                {ATTR_ENTITY_ID: leader},
                blocking=True,
            )

        if len(self._grouped_players) > 1:
            for entity_id in self._grouped_players:
                if (
                    entity_id != leader
                    and self.is_player_available(entity_id)
                    and self.is_player_groupable(entity_id)
                ):
                    await self._hass.services.async_call(
                        MEDIA_PLAYER_DOMAIN,
                        SERVICE_UNJOIN,
                        {ATTR_ENTITY_ID: entity_id},
                        blocking=True,
                    )

        # Restored volumes are not drift, even for speakers muted on the card.
        self._is_active = False
        if self._restore_volumes_on_stop:
            for entity_id, snapshot in self._snapshots.items():
                if self.is_player_available(entity_id):
                    await self._async_restore_player_snapshot(entity_id, snapshot)

        self._ownership.release(self._entry_id)
        await self._async_clear_snapshots()

        self._leader_player = None
        self._active_players = []
        self._grouped_players = []
        self._current_area_id = None
        self._snapshots.clear()
        self._echo_suppression.clear()
        self._ramping_down.clear()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _capture_snapshot(self, entity_id: str) -> PlayerSnapshot:
        """Read current volume_level and is_volume_muted from hass.states."""
        state = self._hass.states.get(entity_id)
        if state is None:
            return PlayerSnapshot()
        vol = state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL)
        muted = state.attributes.get(ATTR_MEDIA_VOLUME_MUTED)
        return PlayerSnapshot(
            volume_level=float(vol) if vol is not None else None,
            is_volume_muted=bool(muted) if muted is not None else None,
        )

    def _resolve_initial_volume(
        self,
        *,
        active_area_id: str | None,
        active_players: list[str],
        leader: str,
        fallback_volume: float | None,
    ) -> float:
        """Resolve initial target volume for session start."""
        if active_area_id is not None and active_area_id in self._remembered_volumes:
            return self._remembered_volumes[active_area_id]
        if fallback_volume is not None:
            return _clamp_volume(fallback_volume)
        for entity_id in active_players:
            snap = self._snapshots.get(entity_id)
            if snap is not None and snap.volume_level is not None:
                return _clamp_volume(snap.volume_level)
        leader_snap = self._snapshots.get(leader)
        if leader_snap is not None and leader_snap.volume_level is not None:
            return _clamp_volume(leader_snap.volume_level)
        return DEFAULT_VOLUME_LEVEL

    def _is_player_muted(self, entity_id: str) -> bool:
        """Return True if entity_id state currently reports is_volume_muted=True."""
        state = self._hass.states.get(entity_id)
        if state is None:
            return False
        return bool(state.attributes.get(ATTR_MEDIA_VOLUME_MUTED, False))

    def _get_player_volume(self, entity_id: str) -> float:
        """Return current player volume_level or fallback to current_volume."""
        state = self._hass.states.get(entity_id)
        if state is not None:
            vol = state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL)
            if vol is not None:
                return _clamp_volume(float(vol))
        return self._current_volume

    def _collect_leaving_players(self, target_players: list[str]) -> list[str]:
        """Collect active and mid-ramp-down players that are not in target_players."""
        leaving: list[str] = []
        seen: set[str] = set()
        for entity_id in [*self._active_players, *self._ramping_down]:
            if entity_id not in target_players and entity_id not in seen:
                seen.add(entity_id)
                if self.is_player_available(entity_id):
                    leaving.append(entity_id)
        return leaving

    async def _async_save_snapshots(self) -> None:
        """Persist current player snapshots to HA Store."""
        payload = {
            "snapshots": {
                entity_id: snapshot.to_dict() for entity_id, snapshot in self._snapshots.items()
            }
        }
        await self._store.async_save(payload)

    async def _async_clear_snapshots(self) -> None:
        """Clear persisted player snapshots from HA Store."""
        await self._store.async_remove()
        if hasattr(self._store, "_data"):
            self._store._data = None  # noqa: SLF001

    async def _async_restore_player_snapshot(
        self,
        entity_id: str,
        snapshot: PlayerSnapshot,
    ) -> None:
        """Restore volume_level and is_volume_muted for one player."""
        if snapshot.volume_level is not None:
            await self._async_set_volume(entity_id, snapshot.volume_level)
        if snapshot.is_volume_muted is not None:
            await self._async_set_mute(entity_id, snapshot.is_volume_muted)

    async def _async_join_members(self, leader: str, members: list[str]) -> None:
        """Call media_player.join on leader with members."""
        await self._hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            SERVICE_JOIN,
            {ATTR_ENTITY_ID: leader, ATTR_GROUP_MEMBERS: members},
            blocking=True,
        )

    async def _async_verify_group_membership(self) -> None:
        """Re-join any available groupable members missing from leader's group_members."""
        leader = self._leader_player
        if leader is None or not self.is_player_available(leader):
            return
        if not self.is_player_groupable(leader):
            return
        leader_state = self._hass.states.get(leader)
        if leader_state is None:
            return
        current_members = leader_state.attributes.get(ATTR_GROUP_MEMBERS)
        if not isinstance(current_members, (list, tuple)):
            return

        current_set = set(current_members)
        missing = [
            entity_id
            for entity_id in self.all_managed_players
            if entity_id != leader
            and entity_id not in current_set
            and self.is_player_available(entity_id)
            and self.is_player_groupable(entity_id)
            and not self._ownership.is_owned_by_other(self._entry_id, entity_id)
        ]
        if missing:
            self._ownership.claim(self._entry_id, missing)
            await self._async_join_members(leader, missing)
            for entity_id in missing:
                if entity_id not in self._grouped_players:
                    self._grouped_players.append(entity_id)

    async def _async_set_volume(self, entity_id: str, volume_level: float) -> None:
        """Set player volume_level and record echo suppression."""
        # A card mute can arrive mid-crossfade. Let the other speakers finish.
        if self._is_active and entity_id in self._muted_players and volume_level > 0:
            return
        clamped = _clamp_volume(volume_level)
        self._echo_suppression[entity_id] = (
            clamped,
            time.monotonic() + ECHO_SUPPRESSION_SECONDS,
        )
        await self._hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            SERVICE_VOLUME_SET,
            {ATTR_ENTITY_ID: entity_id, ATTR_MEDIA_VOLUME_LEVEL: clamped},
            blocking=True,
        )

    async def _async_set_mute(self, entity_id: str, is_muted: bool) -> None:
        """Set player is_volume_muted."""
        await self._hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            SERVICE_VOLUME_MUTE,
            {ATTR_ENTITY_ID: entity_id, ATTR_MEDIA_VOLUME_MUTED: is_muted},
            blocking=True,
        )

    async def _cancel_ramp(self) -> None:
        """Cancel any in-flight volume ramp task cleanly."""
        task = self._ramp_task
        if task is not None:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            if self._ramp_task is task:
                self._ramp_task = None

    async def _async_ramp_volumes(
        self,
        *,
        entering: list[str],
        leaving: list[str],
        target_volume: float,
    ) -> None:
        """Run a cancellable instant or stepped crossfade between entering and leaving."""
        self._ramping_down.update(leaving)

        async def _execute() -> None:
            unmute_tasks = [
                self._async_set_mute(entity_id, False)
                for entity_id in entering
                if self._is_player_muted(entity_id)
            ]
            if unmute_tasks:
                await asyncio.gather(*unmute_tasks)

            if self._volume_ramp_ms <= 0:
                tasks = [
                    *(self._async_set_volume(eid, target_volume) for eid in entering),
                    *(self._async_set_volume(eid, 0.0) for eid in leaving),
                ]
                if tasks:
                    await asyncio.gather(*tasks)
                self._ramping_down.difference_update(leaving)
                return

            leaving_starts = {eid: self._get_player_volume(eid) for eid in leaving}
            step_ms = RAMP_STEP_INTERVAL_S * 1000.0
            steps = max(2, math.ceil(self._volume_ramp_ms / step_ms))
            step_sleep = (self._volume_ramp_ms / 1000.0) / steps

            for step in range(1, steps + 1):
                fraction = step / steps
                step_tasks = []
                for eid in entering:
                    vol = target_volume if step == steps else round(target_volume * fraction, 4)
                    step_tasks.append(self._async_set_volume(eid, vol))
                for eid in leaving:
                    start_vol = leaving_starts[eid]
                    if start_vol <= 0.0 and step > 1:
                        continue
                    vol = (
                        0.0
                        if step == steps or start_vol <= 0.0
                        else round(start_vol * (1.0 - fraction), 4)
                    )
                    step_tasks.append(self._async_set_volume(eid, vol))

                if step_tasks:
                    await asyncio.gather(*step_tasks)
                if step < steps:
                    await asyncio.sleep(step_sleep)

            self._ramping_down.difference_update(leaving)

        task = asyncio.create_task(_execute())
        self._ramp_task = task
        try:
            await task
        except asyncio.CancelledError:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
                raise
            _LOGGER.debug("Volume ramp cancelled for entry %s", self._entry_id)
        finally:
            if self._ramp_task is task:
                self._ramp_task = None


def _clamp_volume(volume: float) -> float:
    """Clamp a volume level into [0.0, 1.0]."""
    return max(0.0, min(1.0, float(volume)))
