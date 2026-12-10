"""Virtual follow-me MediaPlayer entity for Helpmeet: Bermuda Music."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.media_player import (
    ATTR_APP_ID,
    ATTR_APP_NAME,
    ATTR_ENTITY_PICTURE,
    ATTR_INPUT_SOURCE,
    ATTR_INPUT_SOURCE_LIST,
    ATTR_MEDIA_ALBUM_ARTIST,
    ATTR_MEDIA_ALBUM_NAME,
    ATTR_MEDIA_ANNOUNCE,
    ATTR_MEDIA_ARTIST,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_CONTENT_TYPE,
    ATTR_MEDIA_DURATION,
    ATTR_MEDIA_ENQUEUE,
    ATTR_MEDIA_EXTRA,
    ATTR_MEDIA_POSITION,
    ATTR_MEDIA_POSITION_UPDATED_AT,
    ATTR_MEDIA_REPEAT,
    ATTR_MEDIA_SEEK_POSITION,
    ATTR_MEDIA_SHUFFLE,
    ATTR_MEDIA_TITLE,
    ATTR_MEDIA_TRACK,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    ATTR_SOUND_MODE,
    ATTR_SOUND_MODE_LIST,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    SERVICE_MEDIA_NEXT_TRACK,
    SERVICE_MEDIA_PAUSE,
    SERVICE_MEDIA_PLAY,
    SERVICE_MEDIA_PREVIOUS_TRACK,
    SERVICE_MEDIA_SEEK,
    SERVICE_PLAY_MEDIA,
    SERVICE_REPEAT_SET,
    SERVICE_SELECT_SOUND_MODE,
    SERVICE_SELECT_SOURCE,
    SERVICE_SHUFFLE_SET,
    BrowseError,
    BrowseMedia,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
)
from homeassistant.components.media_player.const import (
    DATA_COMPONENT as MEDIA_PLAYER_DATA_COMPONENT,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_ACTIVE_PLAYERS,
    ATTR_AWAY,
    ATTR_CURRENT_AREA_ID,
    ATTR_CURRENT_AREA_NAME,
    ATTR_CURRENT_FLOOR_ID,
    ATTR_CURRENT_FLOOR_NAME,
    ATTR_DETAILS_EXPANDED,
    ATTR_GROUPED_PLAYERS,
    ATTR_LEADER_PLAYER,
    ATTR_MUTED_PLAYERS,
    ATTR_ROOM_ALLOCATIONS,
    CONF_NAME,
    DATA_COORDINATORS,
    DEFAULT_NAME,
    DOMAIN,
)
from .coordinator import BermudaMusicCoordinator

BASE_SUPPORTED_FEATURES = (
    MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.PLAY_MEDIA
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Bermuda Music virtual media player."""
    coordinator: BermudaMusicCoordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]
    async_add_entities([BermudaMusicMediaPlayer(coordinator, entry)])


class BermudaMusicMediaPlayer(MediaPlayerEntity, RestoreEntity):
    """Virtual follow-me media player proxying leader metadata and grouped volumes."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(self, coordinator: BermudaMusicCoordinator, entry: ConfigEntry) -> None:
        """Initialize the virtual media player."""
        self._coordinator = coordinator
        self._entry = entry
        entry_name = str(
            entry.options.get(CONF_NAME) or entry.data.get(CONF_NAME) or entry.title or DEFAULT_NAME
        )
        self._attr_unique_id = f"{entry.entry_id}_media_player"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry_name,
            manufacturer="Helpmeet",
            model="Bermuda Music",
        )
        self._explicit_volume: float | None = None

    async def async_added_to_hass(self) -> None:
        """Restore per-room remembered volumes and register coordinator listener."""
        await super().async_added_to_hass()

        if (last_state := await self.async_get_last_state()) is not None:
            raw_remembered = last_state.attributes.get("remembered_volumes")
            if isinstance(raw_remembered, dict):
                restored_map = {
                    area_id: float(vol)
                    for area_id, vol in raw_remembered.items()
                    if isinstance(area_id, str) and isinstance(vol, (int, float))
                }
                if restored_map:
                    self._coordinator.volume_controller.set_remembered_volumes(restored_map)

            raw_vol = last_state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL)
            if isinstance(raw_vol, (int, float)):
                clamped = max(0.0, min(1.0, float(raw_vol)))
                self._explicit_volume = clamped
                await self._coordinator.volume_controller.async_set_active_volume(clamped)

        self.async_on_remove(self._coordinator.add_listener(self._handle_coordinator_update))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write updated entity state when coordinator notifies."""
        self.async_write_ha_state()

    def _leader_state(self) -> State | None:
        """Return the State object for the current leader when a session is active."""
        vc = self._coordinator.volume_controller
        if not vc.is_active or vc.leader_player is None:
            return None
        return self.hass.states.get(vc.leader_player)

    def _preview_state(self) -> State | None:
        """Return leader state when active, or first available managed player when idle."""
        if (leader_state := self._leader_state()) is not None:
            return leader_state
        for entity_id in self._coordinator.volume_controller.all_managed_players:
            state = self.hass.states.get(entity_id)
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                return state
        return None

    def _resolve_area_name(self, area_id: str | None) -> str | None:
        """Resolve an area_id to its canonical Area name."""
        if area_id is None:
            return None
        area = ar.async_get(self.hass).async_get_area(area_id)
        return area.name if area is not None else None

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        """Dynamically compute supported features from leader or first available player."""
        features = BASE_SUPPORTED_FEATURES
        source_state = self._preview_state()
        if source_state is not None:
            raw_features = source_state.attributes.get(ATTR_SUPPORTED_FEATURES, 0)
            try:
                features |= (
                    MediaPlayerEntityFeature(int(raw_features)) & ~MediaPlayerEntityFeature.GROUPING
                )
            except TypeError, ValueError:
                pass
        return features

    @property
    def state(self) -> MediaPlayerState:
        """Return OFF when idle, or proxy leader's playback state when active."""
        if not self._coordinator.volume_controller.is_active:
            return MediaPlayerState.OFF
        leader_state = self._leader_state()
        if leader_state is None or leader_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return MediaPlayerState.IDLE
        try:
            return MediaPlayerState(leader_state.state)
        except ValueError:
            return MediaPlayerState.IDLE

    @property
    def volume_level(self) -> float | None:
        """Return virtual player volume level."""
        return self._coordinator.volume_controller.current_volume

    @property
    def is_volume_muted(self) -> bool | None:
        """Return True if all active speakers are muted, False if active, None if off."""
        vc = self._coordinator.volume_controller
        if not vc.is_active:
            return None
        active = vc.active_players
        if not active:
            return False
        states = [
            state
            for entity_id in active
            if (state := self.hass.states.get(entity_id)) is not None
            and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        ]
        if not states:
            return False
        return all(bool(state.attributes.get(ATTR_MEDIA_VOLUME_MUTED, False)) for state in states)

    def _leader_attr(self, key: str) -> Any:
        """Read an attribute from the active leader state, or None when inactive."""
        leader_state = self._leader_state()
        if leader_state is None:
            return None
        return leader_state.attributes.get(key)

    @property
    def media_content_id(self) -> str | None:
        """Content ID of current playing media."""
        return self._leader_attr(ATTR_MEDIA_CONTENT_ID)

    @property
    def media_content_type(self) -> MediaType | str | None:
        """Content type of current playing media."""
        return self._leader_attr(ATTR_MEDIA_CONTENT_TYPE)

    @property
    def media_title(self) -> str | None:
        """Title of current playing media."""
        return self._leader_attr(ATTR_MEDIA_TITLE)

    @property
    def media_artist(self) -> str | None:
        """Artist of current playing media."""
        return self._leader_attr(ATTR_MEDIA_ARTIST)

    @property
    def media_album_name(self) -> str | None:
        """Album name of current playing media."""
        return self._leader_attr(ATTR_MEDIA_ALBUM_NAME)

    @property
    def media_album_artist(self) -> str | None:
        """Album artist of current playing media."""
        return self._leader_attr(ATTR_MEDIA_ALBUM_ARTIST)

    @property
    def media_track(self) -> int | None:
        """Track number of current playing media."""
        return self._leader_attr(ATTR_MEDIA_TRACK)

    @property
    def media_duration(self) -> int | None:
        """Duration of current playing media in seconds."""
        return self._leader_attr(ATTR_MEDIA_DURATION)

    @property
    def media_position(self) -> int | None:
        """Position of current playing media in seconds."""
        return self._leader_attr(ATTR_MEDIA_POSITION)

    @property
    def media_position_updated_at(self) -> datetime | None:
        """Timestamp when media_position was last updated."""
        raw = self._leader_attr(ATTR_MEDIA_POSITION_UPDATED_AT)
        if isinstance(raw, datetime):
            return raw
        if isinstance(raw, str):
            return dt_util.parse_datetime(raw)
        return None

    @property
    def media_image_url(self) -> str | None:
        """Image URL of current playing media."""
        if (leader_state := self._leader_state()) is None:
            return None
        return leader_state.attributes.get("media_image_url") or leader_state.attributes.get(
            ATTR_ENTITY_PICTURE
        )

    @property
    def entity_picture(self) -> str | None:
        """Return image URL / picture of current playing media."""
        if (leader_state := self._leader_state()) is None:
            return None
        return leader_state.attributes.get(ATTR_ENTITY_PICTURE) or leader_state.attributes.get(
            "media_image_url"
        )

    @property
    def app_id(self) -> str | None:
        """ID of the current running app."""
        return self._leader_attr(ATTR_APP_ID)

    @property
    def app_name(self) -> str | None:
        """Name of the current running app."""
        return self._leader_attr(ATTR_APP_NAME)

    @property
    def shuffle(self) -> bool | None:
        """Boolean if shuffle is enabled."""
        return self._leader_attr(ATTR_MEDIA_SHUFFLE)

    @property
    def repeat(self) -> RepeatMode | str | None:
        """Return current repeat mode."""
        return self._leader_attr(ATTR_MEDIA_REPEAT)

    @property
    def source(self) -> str | None:
        """Name of the current input source."""
        return self._leader_attr(ATTR_INPUT_SOURCE)

    @property
    def source_list(self) -> list[str] | None:
        """List of available input sources."""
        return self._leader_attr(ATTR_INPUT_SOURCE_LIST)

    @property
    def sound_mode(self) -> str | None:
        """Name of the current sound mode."""
        return self._leader_attr(ATTR_SOUND_MODE)

    @property
    def sound_mode_list(self) -> list[str] | None:
        """List of available sound modes."""
        return self._leader_attr(ATTR_SOUND_MODE_LIST)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return Bermuda Music session, room, floor, allocations, and remembered volumes."""
        vc = self._coordinator.volume_controller
        room_state = self._coordinator.room_state

        if vc.is_active:
            current_area_id = vc.current_area_id
            current_area_name = (
                self._resolve_area_name(current_area_id) if current_area_id is not None else None
            )
        else:
            current_area_id = room_state.area_id
            current_area_name = room_state.area_name

        current_floor_id, current_floor_name = vc.resolve_area_floor(current_area_id)
        room_allocations = vc.compute_room_allocations(
            current_area_id,
            is_away=room_state.is_away,
        )

        return {
            ATTR_CURRENT_AREA_ID: current_area_id,
            ATTR_CURRENT_AREA_NAME: current_area_name,
            ATTR_CURRENT_FLOOR_ID: current_floor_id,
            ATTR_CURRENT_FLOOR_NAME: current_floor_name,
            ATTR_DETAILS_EXPANDED: self._coordinator.details_expanded,
            ATTR_ACTIVE_PLAYERS: vc.active_players,
            ATTR_LEADER_PLAYER: vc.leader_player,
            ATTR_GROUPED_PLAYERS: vc.grouped_players,
            ATTR_MUTED_PLAYERS: sorted(vc.muted_players),
            ATTR_AWAY: room_state.is_away,
            ATTR_ROOM_ALLOCATIONS: room_allocations,
            "remembered_volumes": vc.remembered_volumes,
        }

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    async def async_turn_on(self) -> None:
        """Start a playback session when turning on the virtual player."""
        if not self._coordinator.volume_controller.is_active:
            await self._coordinator.async_start_session(fallback_volume=self._explicit_volume)

    async def async_turn_off(self) -> None:
        """Stop playback, unjoin group, and restore speaker volumes."""
        await self._coordinator.async_end_session(stop_leader=True)

    async def async_play_media(
        self,
        media_type: MediaType | str,
        media_id: str,
        **kwargs: Any,
    ) -> None:
        """Start a session if needed and forward play_media to the leader."""
        vc = self._coordinator.volume_controller
        leader = (
            vc.leader_player
            if vc.is_active
            else await self._coordinator.async_start_session(fallback_volume=self._explicit_volume)
        )
        if leader is None:
            return

        service_data: dict[str, Any] = {
            ATTR_ENTITY_ID: leader,
            ATTR_MEDIA_CONTENT_TYPE: media_type,
            ATTR_MEDIA_CONTENT_ID: media_id,
        }
        for key in (ATTR_MEDIA_ENQUEUE, ATTR_MEDIA_ANNOUNCE, ATTR_MEDIA_EXTRA):
            if key in kwargs and kwargs[key] is not None:
                service_data[key] = kwargs[key]

        await self.hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            SERVICE_PLAY_MEDIA,
            service_data,
            blocking=True,
        )

    async def async_media_play(self) -> None:
        """Start a session if needed and send media_play to the leader."""
        vc = self._coordinator.volume_controller
        leader = (
            vc.leader_player
            if vc.is_active
            else await self._coordinator.async_start_session(fallback_volume=self._explicit_volume)
        )
        if leader is None:
            return
        await self.hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            SERVICE_MEDIA_PLAY,
            {ATTR_ENTITY_ID: leader},
            blocking=True,
        )

    async def _async_forward_leader_service(
        self,
        service: str,
        extra_data: dict[str, Any] | None = None,
    ) -> None:
        """Forward a media_player service call to the active leader."""
        vc = self._coordinator.volume_controller
        if not vc.is_active or vc.leader_player is None:
            return
        data: dict[str, Any] = {ATTR_ENTITY_ID: vc.leader_player}
        if extra_data:
            data.update(extra_data)
        await self.hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            service,
            data,
            blocking=True,
        )

    async def async_media_pause(self) -> None:
        """Pause playback on the active leader."""
        await self._async_forward_leader_service(SERVICE_MEDIA_PAUSE)

    async def async_media_stop(self) -> None:
        """Stop playback, unjoin group, and restore speaker volumes."""
        await self._coordinator.async_end_session(stop_leader=True)

    async def async_media_next_track(self) -> None:
        """Send next track command to the active leader."""
        await self._async_forward_leader_service(SERVICE_MEDIA_NEXT_TRACK)

    async def async_media_previous_track(self) -> None:
        """Send previous track command to the active leader."""
        await self._async_forward_leader_service(SERVICE_MEDIA_PREVIOUS_TRACK)

    async def async_media_seek(self, position: float) -> None:
        """Send seek command to the active leader."""
        await self._async_forward_leader_service(
            SERVICE_MEDIA_SEEK,
            {ATTR_MEDIA_SEEK_POSITION: position},
        )

    async def async_set_shuffle(self, shuffle: bool) -> None:
        """Enable or disable shuffle mode on the active leader."""
        await self._async_forward_leader_service(
            SERVICE_SHUFFLE_SET,
            {ATTR_MEDIA_SHUFFLE: shuffle},
        )

    async def async_set_repeat(self, repeat: RepeatMode) -> None:
        """Set repeat mode on the active leader."""
        await self._async_forward_leader_service(
            SERVICE_REPEAT_SET,
            {ATTR_MEDIA_REPEAT: repeat},
        )

    async def async_select_source(self, source: str) -> None:
        """Select input source on the active leader."""
        await self._async_forward_leader_service(
            SERVICE_SELECT_SOURCE,
            {ATTR_INPUT_SOURCE: source},
        )

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select sound mode on the active leader."""
        await self._async_forward_leader_service(
            SERVICE_SELECT_SOUND_MODE,
            {ATTR_SOUND_MODE: sound_mode},
        )

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Delegate media browsing to the active leader or first available speaker."""
        vc = self._coordinator.volume_controller
        target_id = vc.leader_player if vc.is_active else None
        if target_id is None:
            for entity_id in vc.all_managed_players:
                if vc.is_player_available(entity_id):
                    target_id = entity_id
                    break

        component = self.hass.data.get(MEDIA_PLAYER_DATA_COMPONENT)
        if target_id is not None and component is not None:
            target_entity = component.get_entity(target_id)
            if target_entity is not None:
                return await target_entity.async_browse_media(
                    media_content_type,
                    media_content_id,
                )

        raise BrowseError("No available media player to browse")

    async def async_set_volume_level(self, volume: float) -> None:
        """Set volume on active room speakers (or remember idle volume)."""
        self._explicit_volume = max(0.0, min(1.0, float(volume)))
        await self._coordinator.volume_controller.async_set_active_volume(volume)
        self.async_write_ha_state()

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute currently active room speakers."""
        if self._coordinator.volume_controller.is_active:
            await self._coordinator.volume_controller.async_set_active_mute(mute)
            self.async_write_ha_state()
