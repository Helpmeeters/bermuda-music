"""End-to-end tests for BermudaMusicMediaPlayer, BermudaMusicRoomSensor, and coordinator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.bermuda_music.const import (
    ATTR_ACTIVE_PLAYERS,
    ATTR_AWAY,
    ATTR_CURRENT_AREA_ID,
    ATTR_CURRENT_FLOOR_ID,
    ATTR_CURRENT_FLOOR_NAME,
    ATTR_DETAILS_EXPANDED,
    ATTR_GROUPED_PLAYERS,
    ATTR_LEADER_PLAYER,
    ATTR_MUTED_PLAYERS,
    ATTR_ROOM_ALLOCATIONS,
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
    CONF_VOLUME_RAMP_MS,
    DATA_COORDINATORS,
    DATA_UI_STORE,
    DOMAIN,
    ROLE_AREA,
    ROLE_BACKUP,
    ROLE_FLOOR,
    ROLE_INACTIVE,
)
from homeassistant.components.media_player import (
    ATTR_MEDIA_ENQUEUE,
    ATTR_MEDIA_EXTRA,
    ATTR_MEDIA_REPEAT,
    ATTR_MEDIA_SEEK_POSITION,
    ATTR_MEDIA_SHUFFLE,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
)
from homeassistant.components.media_player.const import (
    DATA_COMPONENT as MEDIA_PLAYER_DATA_COMPONENT,
)
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from .conftest import (
    GROUPABLE_FEATURES,
    RecordedSpeakerCalls,
    create_area,
    create_floor,
    setup_recording_speakers,
)


def _calls_for(calls: list, entity_id: str) -> list:
    """Filter service calls targeting entity_id."""
    return [call for call in calls if call.data.get("entity_id") == entity_id]


async def _advance_time(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    seconds: float,
) -> None:
    """Advance HA clock and process scheduled callbacks."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup_three_room_entry(
    hass: HomeAssistant,
    *,
    name: str = "Drew's Bermuda Music",
    dwell_seconds: int = 0,
    away_behavior: str = AWAY_PAUSE_AFTER_TIMEOUT,
    away_timeout_seconds: int = 300,
    volume_ramp_ms: int = 0,
    restore_volumes_on_stop: bool = True,
    with_person: bool = True,
) -> tuple[MockConfigEntry, dict[str, str], dict[str, str], RecordedSpeakerCalls]:
    """Create 3 areas with 3 real RecordingMediaPlayer speakers and a Bermuda Music entry."""
    area_office = create_area(hass, "Man Cave")
    area_kitchen = create_area(hass, "Kitchen Austin")
    area_bedroom = create_area(hass, "Master Bedroom")

    calls, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.30,
            },
            {
                "key": "kitchen",
                "object_id": "yummydoot",
                "area_id": area_kitchen.id,
                "volume_level": 0.50,
            },
            {
                "key": "bedroom",
                "object_id": "sleepydoot",
                "area_id": area_bedroom.id,
                "volume_level": 0.20,
            },
        ],
    )

    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    if with_person:
        hass.states.async_set("person.drew", "home")

    data = {
        CONF_NAME: name,
        CONF_MEDIA_PLAYERS: [players["office"], players["kitchen"], players["bedroom"]],
        CONF_LOCATION_SENSOR: "sensor.drew_current_area",
    }
    if with_person:
        data[CONF_PERSON_ENTITY] = "person.drew"

    entry = MockConfigEntry(
        domain=DOMAIN,
        title=name,
        data=data,
        options={
            CONF_DWELL_SECONDS: dwell_seconds,
            CONF_AWAY_BEHAVIOR: away_behavior,
            CONF_AWAY_TIMEOUT_SECONDS: away_timeout_seconds,
            CONF_VOLUME_RAMP_MS: volume_ramp_ms,
            CONF_RESTORE_VOLUMES_ON_STOP: restore_volumes_on_stop,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    areas = {
        "office": area_office.id,
        "kitchen": area_kitchen.id,
        "bedroom": area_bedroom.id,
    }
    return entry, areas, players, calls


async def test_end_to_end_session_room_switch_memory_and_stop(
    hass: HomeAssistant,
) -> None:
    """Full lifecycle: play_media -> join & 0.0 -> room swap -> volume memory -> stop/turn_off."""
    entry, areas, players, calls = await _setup_three_room_entry(hass)
    ent_reg = er.async_get(hass)
    mp_entity_id = ent_reg.async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    sensor_entity_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_current_room"
    )
    assert mp_entity_id is not None
    assert sensor_entity_id is not None

    # Initial idle state
    mp_state = hass.states.get(mp_entity_id)
    assert mp_state is not None
    assert mp_state.state == MediaPlayerState.OFF
    assert not (mp_state.attributes["supported_features"] & MediaPlayerEntityFeature.GROUPING)

    sensor_state = hass.states.get(sensor_entity_id)
    assert sensor_state is not None
    assert sensor_state.state == "Man Cave"
    assert sensor_state.attributes[ATTR_CURRENT_AREA_ID] == areas["office"]
    assert sensor_state.attributes[ATTR_AWAY] is False

    # Start playback via play_media with enqueue/extra
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "play_media",
        {
            "entity_id": mp_entity_id,
            "media_content_type": "music",
            "media_content_id": "library://playlist/1",
            ATTR_MEDIA_ENQUEUE: "replace",
            ATTR_MEDIA_EXTRA: {"autoplay": True},
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    # Leader is Man Cave speaker; others joined and set to 0.0; play_media forwarded
    assert len(calls.join) == 1
    assert calls.join[0].data == {
        "entity_id": players["office"],
        "group_members": [players["kitchen"], players["bedroom"]],
    }
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.30
    assert _calls_for(calls.volume_set, players["kitchen"])[-1].data["volume_level"] == 0.0
    assert _calls_for(calls.volume_set, players["bedroom"])[-1].data["volume_level"] == 0.0

    assert len(calls.play_media) == 1
    assert calls.play_media[0].data == {
        "entity_id": players["office"],
        "media_content_type": "music",
        "media_content_id": "library://playlist/1",
        ATTR_MEDIA_ENQUEUE: "replace",
        ATTR_MEDIA_EXTRA: {"autoplay": True},
    }
    assert hass.states.get(mp_entity_id).state == MediaPlayerState.PLAYING

    # User adjusts volume on virtual player -> sets office to 0.55 & remembers it
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "volume_set",
        {"entity_id": mp_entity_id, "volume_level": 0.55},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.55
    assert hass.states.get(mp_entity_id).attributes["volume_level"] == 0.55

    # External volume change on active speaker syncs back to virtual player & memory
    hass.states.async_set(
        players["office"],
        MediaPlayerState.PLAYING,
        {
            "volume_level": 0.65,
            "supported_features": int(GROUPABLE_FEATURES),
            "group_members": [players["office"], players["kitchen"], players["bedroom"]],
            "media_title": "Test Song",
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get(mp_entity_id).attributes["volume_level"] == 0.65

    # Move to Kitchen -> NO media_stop or unjoin! Only volume swap
    calls.media_stop.clear()
    calls.unjoin.clear()
    calls.volume_set.clear()

    hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
    await hass.async_block_till_done()

    assert calls.media_stop == []
    assert calls.unjoin == []
    assert _calls_for(calls.volume_set, players["kitchen"])[-1].data["volume_level"] == 0.65
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.0
    assert hass.states.get(sensor_entity_id).state == "Kitchen Austin"
    assert hass.states.get(sensor_entity_id).attributes[ATTR_ACTIVE_PLAYERS] == [players["kitchen"]]

    # Lower Kitchen volume to 0.25, then walk back to Man Cave -> Man Cave restores 0.65
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "volume_set",
        {"entity_id": mp_entity_id, "volume_level": 0.25},
        blocking=True,
    )
    await hass.async_block_till_done()

    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    await hass.async_block_till_done()
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.65
    assert _calls_for(calls.volume_set, players["kitchen"])[-1].data["volume_level"] == 0.0

    # Stop playback via media_stop -> calls media_stop on leader, unjoins, restores snapshots
    calls.volume_set.clear()
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "media_stop",
        {"entity_id": mp_entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert [c.data for c in calls.media_stop] == [{"entity_id": players["office"]}]
    assert [c.data for c in calls.unjoin] == [
        {"entity_id": players["kitchen"]},
        {"entity_id": players["bedroom"]},
    ]
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.30
    assert _calls_for(calls.volume_set, players["kitchen"])[-1].data["volume_level"] == 0.50
    assert _calls_for(calls.volume_set, players["bedroom"])[-1].data["volume_level"] == 0.20
    assert hass.states.get(mp_entity_id).state == MediaPlayerState.OFF

    # turn_on -> starts session again; turn_off -> stops & restores
    calls.media_stop.clear()
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )
    assert hass.states.get(mp_entity_id).state == MediaPlayerState.IDLE
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_off", {"entity_id": mp_entity_id}, blocking=True
    )
    assert len(calls.media_stop) == 1
    assert hass.states.get(mp_entity_id).state == MediaPlayerState.OFF


async def test_metadata_proxying_commands_browse_and_mute(
    hass: HomeAssistant,
) -> None:
    """Metadata attributes, browse_media, and transport/mode commands proxy to leader."""
    entry, _, players, calls = await _setup_three_room_entry(hass)
    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    # media_play starts session and forwards play
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "media_play",
        {"entity_id": mp_entity_id},
        blocking=True,
    )
    assert [c.data for c in calls.media_play] == [{"entity_id": players["office"]}]

    leader_entity = hass.data[MEDIA_PLAYER_DATA_COMPONENT].get_entity(players["office"])
    assert leader_entity is not None
    leader_entity._attr_supported_features |= MediaPlayerEntityFeature.SELECT_SOUND_MODE

    updated_at = datetime(2026, 12, 9, 12, 0, 0, tzinfo=UTC)
    hass.states.async_set(
        players["office"],
        MediaPlayerState.PLAYING,
        {
            "volume_level": 0.30,
            "is_volume_muted": False,
            "supported_features": int(
                GROUPABLE_FEATURES | MediaPlayerEntityFeature.SELECT_SOUND_MODE
            ),
            "media_content_id": "track-42",
            "media_content_type": "music",
            "media_title": "Midnight City",
            "media_artist": "M83",
            "media_album_name": "Hurry Up, We're Dreaming",
            "media_album_artist": "M83",
            "media_track": 3,
            "media_duration": 244,
            "media_position": 45,
            "media_position_updated_at": updated_at,
            "entity_picture": "https://example.com/art.jpg",
            "app_id": "spotify",
            "app_name": "Spotify",
            "shuffle": True,
            "repeat": RepeatMode.ALL,
            "source": "Line In",
            "source_list": ["Line In", "AirPlay"],
            "sound_mode": "Warm",
            "sound_mode_list": ["Flat", "Warm"],
        },
    )
    await hass.async_block_till_done()

    state = hass.states.get(mp_entity_id)
    assert state is not None
    assert state.state == MediaPlayerState.PLAYING
    assert state.attributes["media_title"] == "Midnight City"
    assert state.attributes["media_artist"] == "M83"
    assert state.attributes["media_album_name"] == "Hurry Up, We're Dreaming"
    assert state.attributes["media_album_artist"] == "M83"
    assert state.attributes["media_track"] == 3
    assert state.attributes["media_duration"] == 244
    assert state.attributes["media_position"] == 45
    assert state.attributes["entity_picture"] == "https://example.com/art.jpg"
    assert state.attributes["app_id"] == "spotify"
    assert state.attributes["app_name"] == "Spotify"
    assert state.attributes["shuffle"] is True
    assert state.attributes["repeat"] == RepeatMode.ALL
    assert state.attributes["source"] == "Line In"
    assert state.attributes["source_list"] == ["Line In", "AirPlay"]
    assert state.attributes["sound_mode"] == "Warm"
    assert state.attributes["sound_mode_list"] == ["Flat", "Warm"]
    assert state.attributes["supported_features"] & MediaPlayerEntityFeature.SELECT_SOUND_MODE

    # browse_media delegates to active leader
    mp_entity = hass.data[MEDIA_PLAYER_DATA_COMPONENT].get_entity(mp_entity_id)
    assert mp_entity is not None
    browsed = await mp_entity.async_browse_media(MediaType.MUSIC, "albums")
    assert browsed.title == "Test Library"
    assert browsed.media_content_id == "albums"

    # Forwarded commands
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "media_pause", {"entity_id": mp_entity_id}, blocking=True
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "media_next_track", {"entity_id": mp_entity_id}, blocking=True
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "media_previous_track", {"entity_id": mp_entity_id}, blocking=True
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "media_seek",
        {"entity_id": mp_entity_id, ATTR_MEDIA_SEEK_POSITION: 90.0},
        blocking=True,
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "shuffle_set",
        {"entity_id": mp_entity_id, ATTR_MEDIA_SHUFFLE: False},
        blocking=True,
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "repeat_set",
        {"entity_id": mp_entity_id, ATTR_MEDIA_REPEAT: RepeatMode.ONE},
        blocking=True,
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "select_source",
        {"entity_id": mp_entity_id, "source": "AirPlay"},
        blocking=True,
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "select_sound_mode",
        {"entity_id": mp_entity_id, "sound_mode": "Flat"},
        blocking=True,
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "volume_mute",
        {"entity_id": mp_entity_id, ATTR_MEDIA_VOLUME_MUTED: True},
        blocking=True,
    )

    assert [c.data for c in calls.media_pause] == [{"entity_id": players["office"]}]
    assert [c.data for c in calls.media_next_track] == [{"entity_id": players["office"]}]
    assert [c.data for c in calls.media_previous_track] == [{"entity_id": players["office"]}]
    assert [c.data for c in calls.media_seek] == [
        {"entity_id": players["office"], ATTR_MEDIA_SEEK_POSITION: 90.0}
    ]
    assert [c.data for c in calls.shuffle_set] == [
        {"entity_id": players["office"], ATTR_MEDIA_SHUFFLE: False}
    ]
    assert [c.data for c in calls.repeat_set] == [
        {"entity_id": players["office"], ATTR_MEDIA_REPEAT: RepeatMode.ONE}
    ]
    assert [c.data for c in calls.select_source] == [
        {"entity_id": players["office"], "source": "AirPlay"}
    ]
    assert [c.data for c in calls.select_sound_mode] == [
        {"entity_id": players["office"], "sound_mode": "Flat"}
    ]
    assert [c.data for c in calls.volume_mute] == [
        {"entity_id": players["office"], ATTR_MEDIA_VOLUME_MUTED: True}
    ]


async def test_restore_entity_restores_remembered_volumes(
    hass: HomeAssistant,
) -> None:
    """RestoreEntity restores remembered_volumes and volume_level across restarts."""
    area_office = create_area(hass, "Man Cave")
    area_kitchen = create_area(hass, "Kitchen Austin")
    area_den = create_area(hass, "Den")

    calls, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.30,
            },
            {
                "key": "kitchen",
                "object_id": "yummydoot",
                "area_id": area_kitchen.id,
                "volume_level": 0.30,
            },
            {
                "key": "den",
                "object_id": "comfydoot",
                "area_id": area_den.id,
                "volume_level": 0.30,
            },
        ],
    )
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew's Bermuda Music",
        data={
            CONF_NAME: "Drew's Bermuda Music",
            CONF_MEDIA_PLAYERS: [players["office"], players["kitchen"], players["den"]],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={CONF_DWELL_SECONDS: 0, CONF_VOLUME_RAMP_MS: 0},
    )
    entry.add_to_hass(hass)

    mock_restore_cache(
        hass,
        [
            State(
                "media_player.drew_s_bermuda_music",
                MediaPlayerState.PLAYING,
                {
                    ATTR_MEDIA_VOLUME_LEVEL: 0.42,
                    "remembered_volumes": {area_office.id: 0.68, area_kitchen.id: 0.24},
                },
            )
        ],
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mp_state = hass.states.get("media_player.drew_s_bermuda_music")
    assert mp_state is not None
    assert mp_state.attributes["remembered_volumes"] == {
        area_office.id: 0.68,
        area_kitchen.id: 0.24,
    }
    mp_entity = hass.data[MEDIA_PLAYER_DATA_COMPONENT].get_entity(
        "media_player.drew_s_bermuda_music"
    )
    assert mp_entity is not None
    assert mp_entity.volume_level == 0.42

    # Starting a session in Man Cave uses restored remembered volume 0.68
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "turn_on",
        {"entity_id": "media_player.drew_s_bermuda_music"},
        blocking=True,
    )
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.68
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "turn_off",
        {"entity_id": "media_player.drew_s_bermuda_music"},
        blocking=True,
    )

    # Starting a session in Den (not in remembered_volumes) uses restored fallback volume 0.42
    hass.states.async_set("sensor.drew_current_area", "Den")
    await hass.async_block_till_done()
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        "turn_on",
        {"entity_id": "media_player.drew_s_bermuda_music"},
        blocking=True,
    )
    assert _calls_for(calls.volume_set, players["den"])[-1].data["volume_level"] == 0.42


async def test_away_behaviors_silence_immediate_and_timeout(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Verify silence_all, pause_immediately, and pause_after_timeout away behaviors."""
    area_office = create_area(hass, "Man Cave")
    area_kitchen = create_area(hass, "Kitchen Austin")
    area_bedroom = create_area(hass, "Master Bedroom")

    calls, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.30,
            },
            {
                "key": "kitchen",
                "object_id": "yummydoot",
                "area_id": area_kitchen.id,
                "volume_level": 0.50,
            },
            {
                "key": "bedroom",
                "object_id": "sleepydoot",
                "area_id": area_bedroom.id,
                "volume_level": 0.20,
            },
        ],
    )
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("person.drew", "home")

    async def _make_entry(
        name: str, away_behavior: str, timeout: int = 300
    ) -> tuple[MockConfigEntry, str, str]:
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=name,
            data={
                CONF_NAME: name,
                CONF_MEDIA_PLAYERS: [players["office"], players["kitchen"], players["bedroom"]],
                CONF_LOCATION_SENSOR: "sensor.drew_current_area",
                CONF_PERSON_ENTITY: "person.drew",
            },
            options={
                CONF_DWELL_SECONDS: 0,
                CONF_AWAY_BEHAVIOR: away_behavior,
                CONF_AWAY_TIMEOUT_SECONDS: timeout,
                CONF_VOLUME_RAMP_MS: 0,
            },
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        ent_reg = er.async_get(hass)
        mp_id = ent_reg.async_get_entity_id(
            "media_player", DOMAIN, f"{entry.entry_id}_media_player"
        )
        sensor_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_current_room")
        assert mp_id is not None and sensor_id is not None
        return entry, mp_id, sensor_id

    # 1. silence_all: sets all speakers to 0.0 and keeps session alive
    entry1, mp1, sensor1 = await _make_entry("Silence Test", AWAY_SILENCE_ALL)
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp1}, blocking=True
    )
    calls.volume_set.clear()

    hass.states.async_set("person.drew", "not_home")
    await hass.async_block_till_done()

    assert hass.states.get(sensor1).state == "Away"
    assert hass.states.get(mp1).state != MediaPlayerState.OFF
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.0
    assert calls.media_pause == []

    # Returning home restores audio in current area
    hass.states.async_set("person.drew", "home")
    await hass.async_block_till_done()
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.30
    await hass.config_entries.async_unload(entry1.entry_id)

    # 2. pause_immediately: pauses leader and ends session cleanly
    calls.media_pause.clear()
    calls.unjoin.clear()
    entry2, mp2, _ = await _make_entry("Pause Immediate Test", AWAY_PAUSE_IMMEDIATELY)
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp2}, blocking=True
    )
    hass.states.async_set("person.drew", "not_home")
    await hass.async_block_till_done()

    assert [c.data for c in calls.media_pause] == [{"entity_id": players["office"]}]
    assert len(calls.unjoin) == 2
    assert hass.states.get(mp2).state == MediaPlayerState.OFF
    await hass.config_entries.async_unload(entry2.entry_id)

    # 3. pause_after_timeout: silences first, then pauses + ends after timeout
    calls.media_pause.clear()
    calls.unjoin.clear()
    hass.states.async_set("person.drew", "home")
    entry3, mp3, _ = await _make_entry("Pause Timeout Test", AWAY_PAUSE_AFTER_TIMEOUT, timeout=60)
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp3}, blocking=True
    )
    calls.volume_set.clear()

    hass.states.async_set("person.drew", "not_home")
    await hass.async_block_till_done()

    # Immediately silenced, not paused yet
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.0
    assert calls.media_pause == []

    # Return home before timeout -> cancels away pause timer
    await _advance_time(hass, freezer, 30)
    hass.states.async_set("person.drew", "home")
    await hass.async_block_till_done()
    await _advance_time(hass, freezer, 40)
    assert calls.media_pause == []
    assert hass.states.get(mp3).state != MediaPlayerState.OFF

    # Leave again and let full timeout elapse
    hass.states.async_set("person.drew", "not_home")
    await hass.async_block_till_done()
    await _advance_time(hass, freezer, 61)
    assert [c.data for c in calls.media_pause] == [{"entity_id": players["office"]}]
    assert hass.states.get(mp3).state == MediaPlayerState.OFF


async def test_leader_failover_and_member_reconnect_via_coordinator(
    hass: HomeAssistant,
) -> None:
    """Coordinator handles leader unavailable failover and member reconnect automatically."""
    entry, _, players, calls = await _setup_three_room_entry(hass)
    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    # Make bedroom unavailable before starting session
    hass.states.async_set(players["bedroom"], STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )
    state = hass.states.get(mp_entity_id)
    assert state.attributes[ATTR_LEADER_PLAYER] == players["office"]
    assert state.attributes[ATTR_GROUPED_PLAYERS] == [players["office"], players["kitchen"]]

    # Bedroom comes back online mid-session -> auto-joined at 0.0
    calls.join.clear()
    calls.volume_set.clear()
    hass.states.async_set(
        players["bedroom"],
        MediaPlayerState.IDLE,
        {"volume_level": 0.7, "supported_features": int(GROUPABLE_FEATURES)},
    )
    await hass.async_block_till_done()

    assert calls.join[0].data == {
        "entity_id": players["office"],
        "group_members": [players["bedroom"]],
    }
    assert _calls_for(calls.volume_set, players["bedroom"])[-1].data["volume_level"] == 0.0

    # Leader (office) goes unavailable -> kitchen becomes new leader
    calls.join.clear()
    hass.states.async_set(players["office"], STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    state = hass.states.get(mp_entity_id)
    assert state.attributes[ATTR_LEADER_PLAYER] == players["kitchen"]
    assert players["bedroom"] in state.attributes[ATTR_GROUPED_PLAYERS]
    assert players["office"] not in state.attributes[ATTR_ACTIVE_PLAYERS]


async def test_room_allocations_floor_players_and_backup_e2e(
    hass: HomeAssistant,
) -> None:
    """media_player and sensor expose live room_allocations and floor metadata idle & playing."""
    floor_main = create_floor(hass, "Main Floor", level=1)
    area_cave = create_area(hass, "Man Cave", floor_id=floor_main.floor_id)
    create_area(hass, "Main Hall", floor_id=floor_main.floor_id)
    area_patio = create_area(hass, "Patio")  # no floor, has backup speaker

    calls, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "cave",
                "object_id": "manlydoot",
                "name": "Man Cave Speaker",
                "area_id": area_cave.id,
                "volume_level": 0.40,
            },
            {
                "key": "floor_sub",
                "object_id": "main_floor_audio",
                "name": "Main Floor Audio",
                "volume_level": 0.25,
            },
        ],
    )
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("person.drew", "home")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew's Bermuda Music",
        data={
            CONF_NAME: "Drew's Bermuda Music",
            CONF_MEDIA_PLAYERS: [players["cave"]],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_PERSON_ENTITY: "person.drew",
        },
        options={
            CONF_DWELL_SECONDS: 0,
            CONF_VOLUME_RAMP_MS: 0,
            CONF_AWAY_BEHAVIOR: AWAY_SILENCE_ALL,
            CONF_FLOOR_MEDIA_PLAYERS: {floor_main.floor_id: [players["floor_sub"]]},
            CONF_AREA_BACKUP_PLAYERS: {area_patio.id: players["cave"]},
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    mp_id = ent_reg.async_get_entity_id("media_player", DOMAIN, f"{entry.entry_id}_media_player")
    sensor_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_current_room")
    assert mp_id is not None and sensor_id is not None

    # 1. When IDLE (OFF), room_allocations shows projected will_play & target_volume + floor info
    idle_mp = hass.states.get(mp_id)
    assert idle_mp.state == MediaPlayerState.OFF
    assert idle_mp.attributes[ATTR_CURRENT_FLOOR_ID] == floor_main.floor_id
    assert idle_mp.attributes[ATTR_CURRENT_FLOOR_NAME] == "Main Floor"
    alloc_idle = {a["entity_id"]: a for a in idle_mp.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert alloc_idle[players["cave"]]["role"] == ROLE_AREA
    assert alloc_idle[players["cave"]]["will_play"] is True
    assert alloc_idle[players["cave"]]["is_active"] is False
    assert alloc_idle[players["cave"]]["target_volume"] == 0.35
    assert alloc_idle[players["floor_sub"]]["role"] == ROLE_FLOOR
    assert alloc_idle[players["floor_sub"]]["will_play"] is True
    assert alloc_idle[players["floor_sub"]]["is_active"] is False

    idle_sensor = hass.states.get(sensor_id)
    assert idle_sensor.attributes[ATTR_CURRENT_FLOOR_ID] == floor_main.floor_id
    assert idle_sensor.attributes[ATTR_CURRENT_FLOOR_NAME] == "Main Floor"
    assert len(idle_sensor.attributes[ATTR_ROOM_ALLOCATIONS]) == 2

    # 2. When PLAYING, floor player and area player are both active & grouped
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_id}, blocking=True
    )
    await hass.async_block_till_done()
    playing_mp = hass.states.get(mp_id)
    alloc_playing = {a["entity_id"]: a for a in playing_mp.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert alloc_playing[players["cave"]]["is_active"] is True
    assert alloc_playing[players["floor_sub"]]["is_active"] is True
    assert _calls_for(calls.volume_set, players["floor_sub"])[-1].data["volume_level"] == 0.40

    # 3. Walk to Main Hall (no direct speaker, on Main Floor) -> floor player stays active
    hass.states.async_set("sensor.drew_current_area", "Main Hall")
    await hass.async_block_till_done()
    hall_mp = hass.states.get(mp_id)
    alloc_hall = {a["entity_id"]: a for a in hall_mp.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert alloc_hall[players["cave"]]["role"] == ROLE_INACTIVE
    assert alloc_hall[players["cave"]]["will_play"] is False
    assert alloc_hall[players["cave"]]["is_active"] is False
    assert alloc_hall[players["floor_sub"]]["role"] == ROLE_FLOOR
    assert alloc_hall[players["floor_sub"]]["will_play"] is True
    assert alloc_hall[players["floor_sub"]]["is_active"] is True

    # 4. Walk to Patio (no floor, backup = cave) -> cave plays with role=backup
    hass.states.async_set("sensor.drew_current_area", "Patio")
    await hass.async_block_till_done()
    patio_mp = hass.states.get(mp_id)
    assert patio_mp.attributes[ATTR_CURRENT_FLOOR_ID] is None
    assert patio_mp.attributes[ATTR_CURRENT_FLOOR_NAME] is None
    alloc_patio = {a["entity_id"]: a for a in patio_mp.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert alloc_patio[players["cave"]]["role"] == ROLE_BACKUP
    assert alloc_patio[players["cave"]]["will_play"] is True
    assert alloc_patio[players["cave"]]["is_active"] is True
    assert alloc_patio[players["floor_sub"]]["role"] == ROLE_INACTIVE
    assert alloc_patio[players["floor_sub"]]["will_play"] is False

    # 5. Away -> all allocations will_play=False, target_volume=0.0
    hass.states.async_set("person.drew", "not_home")
    await hass.async_block_till_done()
    away_mp = hass.states.get(mp_id)
    assert all(
        a["will_play"] is False and a["target_volume"] == 0.0 and a["is_active"] is False
        for a in away_mp.attributes[ATTR_ROOM_ALLOCATIONS]
    )


async def test_details_expanded_persists_across_coordinator_restart(
    hass: HomeAssistant,
) -> None:
    """details_expanded defaults to True, updates immediately, and persists across restarts."""
    entry, _, _, _ = await _setup_three_room_entry(hass)
    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    state = hass.states.get(mp_entity_id)
    assert state is not None
    assert state.attributes[ATTR_DETAILS_EXPANDED] is True

    coordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]
    await coordinator.async_set_details_expanded(False)
    await hass.async_block_till_done()

    updated = hass.states.get(mp_entity_id)
    assert updated is not None
    assert updated.attributes[ATTR_DETAILS_EXPANDED] is False

    # Simulate HA restart by unloading and dropping in-memory UI store cache
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.data[DOMAIN].pop(DATA_UI_STORE, None)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    restarted = hass.states.get(mp_entity_id)
    assert restarted is not None
    assert restarted.attributes[ATTR_DETAILS_EXPANDED] is False


async def test_muted_speaker_volume_drift_and_session_restore(hass: HomeAssistant) -> None:
    """A grouped card-muted speaker must stay silent without affecting room memory."""
    entry, _, players, calls = await _setup_three_room_entry(hass)
    coordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]
    muted = players["office"]
    hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
    await hass.async_block_till_done()
    await coordinator.async_set_player_muted(muted, True)
    await coordinator.async_start_session()
    await hass.async_block_till_done()
    assert coordinator.volume_controller.active_players == [players["kitchen"]]

    hass.states.async_set("sensor.drew_current_area", "Master Bedroom")
    await hass.async_block_till_done()
    assert coordinator.volume_controller.active_players == [players["bedroom"]]

    # Even a small increase within the normal volume echo tolerance is audible.
    for level in (0.35, 0.01):
        calls.volume_set.clear()
        await hass.services.async_call(
            MEDIA_PLAYER_DOMAIN,
            "volume_set",
            {"entity_id": muted, ATTR_MEDIA_VOLUME_LEVEL: level},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert [c.data[ATTR_MEDIA_VOLUME_LEVEL] for c in calls.volume_set] == [level, 0.0]
        assert hass.states.get(muted).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.0
        assert coordinator.volume_controller.current_volume == 0.50
        assert coordinator.volume_controller.remembered_volumes == {}

    await coordinator.async_end_session()
    await hass.async_block_till_done()
    assert hass.states.get(muted).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.30


async def test_muted_players_attribute_and_ui_store_backwards_compat(
    hass: HomeAssistant,
) -> None:
    """muted_players attribute updates immediately, persists, and preserves legacy UI store."""
    entry, _, players, calls = await _setup_three_room_entry(hass)
    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    initial = hass.states.get(mp_entity_id)
    assert initial is not None
    assert initial.attributes[ATTR_MUTED_PLAYERS] == []

    coordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]

    # Seed legacy store entry containing ONLY details_expanded (no muted_players key)
    await coordinator._ui_store.async_set_details_expanded(entry.entry_id, False)
    assert await coordinator._ui_store.async_get_muted_players(entry.entry_id) == []

    # Mute office while idle
    await coordinator.async_set_player_muted(players["office"], True)
    await hass.async_block_till_done()

    state = hass.states.get(mp_entity_id)
    assert state is not None
    assert state.attributes[ATTR_MUTED_PLAYERS] == [players["office"]]
    alloc = {a["entity_id"]: a for a in state.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert alloc[players["office"]]["muted"] is True
    assert alloc[players["office"]]["will_play"] is False
    assert alloc[players["office"]]["target_volume"] == 0.0

    # Start session in Man Cave -> muted office speaker starts at 0.0
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.0

    # Unmute mid-session -> office restores to session target volume
    await coordinator.async_set_player_muted(players["office"], False)
    await hass.async_block_till_done()
    assert _calls_for(calls.volume_set, players["office"])[-1].data["volume_level"] == 0.30

    # Mute kitchen and verify persistence + details_expanded preservation across restart
    await coordinator.async_set_player_muted(players["kitchen"], True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.data[DOMAIN].pop(DATA_UI_STORE, None)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    restarted = hass.states.get(mp_entity_id)
    assert restarted is not None
    assert restarted.attributes[ATTR_DETAILS_EXPANDED] is False
    assert restarted.attributes[ATTR_MUTED_PLAYERS] == [players["kitchen"]]
