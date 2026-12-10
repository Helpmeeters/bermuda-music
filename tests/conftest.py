"""Shared pytest fixtures and test helpers for Helpmeet: Bermuda Music."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    MockPlatform,
    async_mock_service,
    mock_integration,
    mock_platform,
)

from custom_components.bermuda_music.const import BERMUDA_DOMAIN
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
)
from homeassistant.config_entries import ConfigFlow
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)

GROUPABLE_FEATURES = (
    MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.PLAY_MEDIA
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.SEEK
    | MediaPlayerEntityFeature.SHUFFLE_SET
    | MediaPlayerEntityFeature.REPEAT_SET
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.BROWSE_MEDIA
    | MediaPlayerEntityFeature.GROUPING
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components/ in every test."""
    return


@dataclass
class MockBermudaDevice:
    """References to a mock Bermuda device and its entities."""

    device_id: str
    slug: str
    area_entity_id: str
    distance_entity_id: str
    battery_entity_id: str | None = None


@dataclass
class MediaPlayerCalls:
    """Recorded media_player service calls."""

    join: list[ServiceCall] = field(default_factory=list)
    unjoin: list[ServiceCall] = field(default_factory=list)
    volume_set: list[ServiceCall] = field(default_factory=list)
    volume_mute: list[ServiceCall] = field(default_factory=list)
    media_play: list[ServiceCall] = field(default_factory=list)
    media_pause: list[ServiceCall] = field(default_factory=list)
    media_stop: list[ServiceCall] = field(default_factory=list)
    play_media: list[ServiceCall] = field(default_factory=list)


def create_area(hass: HomeAssistant, name: str, *, floor_id: str | None = None) -> ar.AreaEntry:
    """Create and return a Home Assistant Area, optionally assigned to a Floor."""
    area = ar.async_get(hass).async_create(name)
    if floor_id is not None:
        area = ar.async_get(hass).async_update(area.id, floor_id=floor_id)
    return area


def create_floor(hass: HomeAssistant, name: str, *, level: int | None = None) -> fr.FloorEntry:
    """Create and return a Home Assistant Floor."""
    return fr.async_get(hass).async_create(name, level=level)


def create_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    identifier: tuple[str, str],
    name: str,
    area_id: str | None = None,
) -> dr.DeviceEntry:
    """Create and return a device registry entry, optionally assigned to an Area."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={identifier},
        name=name,
    )
    if area_id is not None:
        updated = dev_reg.async_update_device(device.id, area_id=area_id)
        if updated is not None:
            device = updated
    return device


def create_entity(
    hass: HomeAssistant,
    domain: str,
    platform: str,
    unique_id: str,
    *,
    config_entry: MockConfigEntry | None = None,
    device_id: str | None = None,
    area_id: str | None = None,
    suggested_object_id: str | None = None,
    original_name: str | None = None,
) -> er.RegistryEntry:
    """Create and return an entity registry entry."""
    ent_reg = er.async_get(hass)
    entry = ent_reg.async_get_or_create(
        domain,
        platform,
        unique_id,
        config_entry=config_entry,
        device_id=device_id,
        suggested_object_id=suggested_object_id,
        original_name=original_name,
    )
    if area_id is not None:
        entry = ent_reg.async_update_entity(entry.entity_id, area_id=area_id)
    return entry


def setup_mock_media_player(
    hass: HomeAssistant,
    object_id: str,
    *,
    name: str | None = None,
    area_id: str | None = None,
    device_area_id: str | None = None,
    config_entry: MockConfigEntry | None = None,
    state: str = "idle",
    volume_level: float = 0.4,
    is_volume_muted: bool = False,
    supported_features: int = int(GROUPABLE_FEATURES),
    group_members: list[str] | None = None,
    extra_attributes: dict[str, Any] | None = None,
) -> str:
    """Register a mock media_player entity and set its state."""
    if config_entry is None:
        config_entry = MockConfigEntry(domain="music_assistant", title="Music Assistant")
        config_entry.add_to_hass(hass)

    device_id: str | None = None
    if device_area_id is not None:
        device = create_device(
            hass,
            config_entry,
            ("music_assistant", object_id),
            name or object_id,
            area_id=device_area_id,
        )
        device_id = device.id

    entry = create_entity(
        hass,
        "media_player",
        "music_assistant",
        object_id,
        config_entry=config_entry,
        device_id=device_id,
        area_id=area_id,
        suggested_object_id=object_id,
        original_name=name or object_id,
    )

    attrs: dict[str, Any] = {
        "friendly_name": name or object_id,
        "volume_level": volume_level,
        "is_volume_muted": is_volume_muted,
        "supported_features": supported_features,
    }
    if group_members is not None:
        attrs["group_members"] = group_members
    if extra_attributes:
        attrs.update(extra_attributes)

    hass.states.async_set(entry.entity_id, state, attrs)
    return entry.entity_id


def setup_mock_bermuda_device(
    hass: HomeAssistant,
    slug: str,
    *,
    name: str | None = None,
    bermuda_entry: MockConfigEntry | None = None,
    area_state: str = "unknown",
    area_id: str | None = None,
    area_name: str | None = None,
    distance: float | None = None,
    distance_unit: str = "ft",
    battery_state: str | None = None,
) -> MockBermudaDevice:
    """Create a mock Bermuda device with area, distance, and optional battery sensors."""
    if bermuda_entry is None:
        bermuda_entry = MockConfigEntry(domain=BERMUDA_DOMAIN, title="Bermuda")
        bermuda_entry.add_to_hass(hass)
    hass.config.components.add(BERMUDA_DOMAIN)

    device = create_device(
        hass,
        bermuda_entry,
        (BERMUDA_DOMAIN, slug),
        name or slug,
    )

    area_entry = create_entity(
        hass,
        "sensor",
        BERMUDA_DOMAIN,
        f"{slug}_area",
        config_entry=bermuda_entry,
        device_id=device.id,
        suggested_object_id=f"{slug}_ble_area",
        original_name=f"{name or slug} Area",
    )
    area_attrs: dict[str, Any] = {"friendly_name": f"{name or slug} Area"}
    if area_id is not None:
        area_attrs["area_id"] = area_id
    if area_name is not None:
        area_attrs["area_name"] = area_name
    hass.states.async_set(area_entry.entity_id, area_state, area_attrs)

    dist_entry = create_entity(
        hass,
        "sensor",
        BERMUDA_DOMAIN,
        f"{slug}_distance",
        config_entry=bermuda_entry,
        device_id=device.id,
        suggested_object_id=f"{slug}_ble_distance",
        original_name=f"{name or slug} Distance",
    )
    dist_attrs: dict[str, Any] = {"unit_of_measurement": distance_unit}
    dist_state = str(distance) if distance is not None else "unknown"
    hass.states.async_set(dist_entry.entity_id, dist_state, dist_attrs)

    battery_entity_id: str | None = None
    if battery_state is not None:
        bat_entry = create_entity(
            hass,
            "sensor",
            "mobile_app",
            f"{slug}_battery_state",
            suggested_object_id=f"{slug}_battery_state",
            original_name=f"{name or slug} Battery State",
        )
        battery_entity_id = bat_entry.entity_id
        hass.states.async_set(battery_entity_id, battery_state)

    return MockBermudaDevice(
        device_id=device.id,
        slug=slug,
        area_entity_id=area_entry.entity_id,
        distance_entity_id=dist_entry.entity_id,
        battery_entity_id=battery_entity_id,
    )


@pytest.fixture
def bermuda_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create a mock Bermuda BLE Trilateration config entry and mark it loaded."""
    entry = MockConfigEntry(domain=BERMUDA_DOMAIN, title="Bermuda BLE Trilateration")
    entry.add_to_hass(hass)
    hass.config.components.add(BERMUDA_DOMAIN)
    return entry


@pytest.fixture
def media_player_calls(hass: HomeAssistant) -> MediaPlayerCalls:
    """Record standard media_player service calls."""
    return MediaPlayerCalls(
        join=async_mock_service(hass, "media_player", "join"),
        unjoin=async_mock_service(hass, "media_player", "unjoin"),
        volume_set=async_mock_service(hass, "media_player", "volume_set"),
        volume_mute=async_mock_service(hass, "media_player", "volume_mute"),
        media_play=async_mock_service(hass, "media_player", "media_play"),
        media_pause=async_mock_service(hass, "media_player", "media_pause"),
        media_stop=async_mock_service(hass, "media_player", "media_stop"),
        play_media=async_mock_service(hass, "media_player", "play_media"),
    )


@dataclass
class RecordedSpeakerCalls:
    """Recorded service calls dispatched to RecordingMediaPlayer entities."""

    join: list[SimpleNamespace] = field(default_factory=list)
    unjoin: list[SimpleNamespace] = field(default_factory=list)
    volume_set: list[SimpleNamespace] = field(default_factory=list)
    volume_mute: list[SimpleNamespace] = field(default_factory=list)
    media_play: list[SimpleNamespace] = field(default_factory=list)
    media_pause: list[SimpleNamespace] = field(default_factory=list)
    media_stop: list[SimpleNamespace] = field(default_factory=list)
    play_media: list[SimpleNamespace] = field(default_factory=list)
    media_next_track: list[SimpleNamespace] = field(default_factory=list)
    media_previous_track: list[SimpleNamespace] = field(default_factory=list)
    media_seek: list[SimpleNamespace] = field(default_factory=list)
    shuffle_set: list[SimpleNamespace] = field(default_factory=list)
    repeat_set: list[SimpleNamespace] = field(default_factory=list)
    select_source: list[SimpleNamespace] = field(default_factory=list)
    select_sound_mode: list[SimpleNamespace] = field(default_factory=list)


class RecordingMediaPlayer(MediaPlayerEntity):
    """Real MediaPlayerEntity test double that records calls and updates HA state."""

    def __init__(
        self,
        object_id: str,
        calls: RecordedSpeakerCalls,
        *,
        name: str | None = None,
        volume_level: float = 0.4,
        is_volume_muted: bool = False,
        initial_state: MediaPlayerState = MediaPlayerState.IDLE,
        supported_features: MediaPlayerEntityFeature = GROUPABLE_FEATURES,
    ) -> None:
        self._object_id = object_id
        self._calls = calls
        self._attr_unique_id = object_id
        self._attr_name = name or object_id
        self._attr_state = initial_state
        self._attr_volume_level = volume_level
        self._attr_is_volume_muted = is_volume_muted
        self._attr_supported_features = supported_features
        self._attr_group_members = [f"media_player.{object_id}"]

    async def async_join_players(self, group_members: list[str]) -> None:
        self._calls.join.append(
            SimpleNamespace(
                data={"entity_id": self.entity_id, "group_members": list(group_members)}
            )
        )
        self._attr_group_members = [self.entity_id, *group_members]
        self.async_write_ha_state()

    async def async_unjoin_player(self) -> None:
        self._calls.unjoin.append(SimpleNamespace(data={"entity_id": self.entity_id}))
        self._attr_group_members = [self.entity_id]
        self.async_write_ha_state()

    async def async_set_volume_level(self, volume: float) -> None:
        self._calls.volume_set.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "volume_level": volume})
        )
        self._attr_volume_level = volume
        self.async_write_ha_state()

    async def async_mute_volume(self, mute: bool) -> None:
        self._calls.volume_mute.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "is_volume_muted": mute})
        )
        self._attr_is_volume_muted = mute
        self.async_write_ha_state()

    async def async_play_media(
        self,
        media_type: MediaType | str,
        media_id: str,
        **kwargs: Any,
    ) -> None:
        payload: dict[str, Any] = {
            "entity_id": self.entity_id,
            "media_content_type": media_type,
            "media_content_id": media_id,
        }
        for key in ("enqueue", "announce", "extra"):
            if key in kwargs and kwargs[key] is not None:
                payload[key] = kwargs[key]
        self._calls.play_media.append(SimpleNamespace(data=payload))
        self._attr_state = MediaPlayerState.PLAYING
        self._attr_media_content_type = media_type
        self._attr_media_content_id = media_id
        self.async_write_ha_state()

    async def async_media_play(self) -> None:
        self._calls.media_play.append(SimpleNamespace(data={"entity_id": self.entity_id}))
        self._attr_state = MediaPlayerState.PLAYING
        self.async_write_ha_state()

    async def async_media_pause(self) -> None:
        self._calls.media_pause.append(SimpleNamespace(data={"entity_id": self.entity_id}))
        self._attr_state = MediaPlayerState.PAUSED
        self.async_write_ha_state()

    async def async_media_stop(self) -> None:
        self._calls.media_stop.append(SimpleNamespace(data={"entity_id": self.entity_id}))
        self._attr_state = MediaPlayerState.IDLE
        self.async_write_ha_state()

    async def async_media_next_track(self) -> None:
        self._calls.media_next_track.append(SimpleNamespace(data={"entity_id": self.entity_id}))

    async def async_media_previous_track(self) -> None:
        self._calls.media_previous_track.append(SimpleNamespace(data={"entity_id": self.entity_id}))

    async def async_media_seek(self, position: float) -> None:
        self._calls.media_seek.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "seek_position": position})
        )

    async def async_set_shuffle(self, shuffle: bool) -> None:
        self._calls.shuffle_set.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "shuffle": shuffle})
        )

    async def async_set_repeat(self, repeat: RepeatMode) -> None:
        self._calls.repeat_set.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "repeat": repeat})
        )

    async def async_select_source(self, source: str) -> None:
        self._calls.select_source.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "source": source})
        )

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        self._calls.select_sound_mode.append(
            SimpleNamespace(data={"entity_id": self.entity_id, "sound_mode": sound_mode})
        )

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        return BrowseMedia(
            media_class=MediaClass.DIRECTORY,
            media_content_id=media_content_id or "root",
            media_content_type=media_content_type or MediaType.MUSIC,
            title="Test Library",
            can_play=False,
            can_expand=True,
        )


async def setup_recording_speakers(
    hass: HomeAssistant,
    specs: list[dict[str, Any]],
) -> tuple[RecordedSpeakerCalls, dict[str, str]]:
    """Set up real MediaPlayerEntity speakers via a mock music_assistant platform."""
    calls = RecordedSpeakerCalls()
    entities = [
        RecordingMediaPlayer(
            spec["object_id"],
            calls,
            name=spec.get("name"),
            volume_level=spec.get("volume_level", 0.4),
            is_volume_muted=spec.get("is_volume_muted", False),
            initial_state=spec.get("state", MediaPlayerState.IDLE),
            supported_features=spec.get("supported_features", GROUPABLE_FEATURES),
        )
        for spec in specs
    ]

    async def _async_setup_ma_entry(
        hass_inner: HomeAssistant,
        entry_inner: MockConfigEntry,
    ) -> bool:
        await hass_inner.config_entries.async_forward_entry_setups(
            entry_inner, [Platform.MEDIA_PLAYER]
        )
        return True

    async def _async_setup_entry(
        _hass: HomeAssistant,
        _entry: MockConfigEntry,
        async_add_entities: Any,
    ) -> None:
        async_add_entities(entities)

    class _TestSpeakersFlow(ConfigFlow, domain="test_speakers"):
        VERSION = 1

    mock_integration(
        hass,
        MockModule("test_speakers", async_setup_entry=_async_setup_ma_entry),
    )
    mock_platform(
        hass,
        "test_speakers.config_flow",
        MockPlatform(),
    )
    mock_platform(
        hass,
        "test_speakers.media_player",
        MockPlatform(async_setup_entry=_async_setup_entry),
    )
    ma_entry = MockConfigEntry(domain="test_speakers", title="Test Speakers")
    ma_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(ma_entry.entry_id)
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    entity_map: dict[str, str] = {}
    for spec, entity in zip(specs, entities, strict=True):
        if (area_id := spec.get("area_id")) is not None:
            ent_reg.async_update_entity(entity.entity_id, area_id=area_id)
        entity_map[spec["key"]] = entity.entity_id
    await hass.async_block_till_done()

    return calls, entity_map
