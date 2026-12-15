"""Tests for the Bermuda Music VolumeController, ownership registry, and snapshots."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from custom_components.bermuda_music.const import (
    DEFAULT_VOLUME_LEVEL,
    ROLE_AREA,
    ROLE_BACKUP,
    ROLE_FLOOR,
    ROLE_INACTIVE,
    UNMAPPED_KEEP_LAST,
    UNMAPPED_SILENCE_ALL,
)
from custom_components.bermuda_music.volume_controller import (
    PlayerSnapshot,
    SpeakerOwnershipRegistry,
    VolumeController,
)
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import (
    GROUPABLE_FEATURES,
    MediaPlayerCalls,
    create_area,
    create_floor,
    setup_mock_media_player,
)


def _calls_for(calls: list, entity_id: str) -> list:
    """Filter recorded service calls targeting entity_id."""
    return [call for call in calls if call.data.get("entity_id") == entity_id]


def test_player_snapshot_roundtrip() -> None:
    """PlayerSnapshot serializes and deserializes including None fields."""
    snap = PlayerSnapshot(volume_level=0.42, is_volume_muted=True)
    assert PlayerSnapshot.from_dict(snap.to_dict()) == snap

    empty = PlayerSnapshot()
    assert PlayerSnapshot.from_dict(empty.to_dict()) == empty


def test_speaker_ownership_registry() -> None:
    """SpeakerOwnershipRegistry tracks, claims, and releases per-entry ownership."""
    reg = SpeakerOwnershipRegistry()

    claimed_a = reg.claim("entry_a", ["media_player.s1", "media_player.s2", "media_player.s1"])
    assert claimed_a == ["media_player.s1", "media_player.s2"]
    assert reg.owner_of("media_player.s1") == "entry_a"
    assert reg.is_owned_by_other("entry_b", "media_player.s1") is True
    assert reg.is_owned_by_other("entry_a", "media_player.s1") is False

    # Entry B can only claim unowned s3
    claimed_b = reg.claim("entry_b", ["media_player.s1", "media_player.s3"])
    assert claimed_b == ["media_player.s3"]
    assert reg.owner_of("media_player.s3") == "entry_b"

    # Re-claiming already owned speaker by same entry succeeds
    assert reg.claim("entry_a", ["media_player.s1"]) == ["media_player.s1"]

    # Partial release vs full release
    reg.release("entry_a", ["media_player.s1"])
    assert reg.owner_of("media_player.s1") is None
    assert reg.owner_of("media_player.s2") == "entry_a"

    reg.release("entry_a")
    assert reg.owner_of("media_player.s2") is None
    assert reg.owner_of("media_player.s3") == "entry_b"


async def test_area_resolution_and_missing_unassigned(hass: HomeAssistant) -> None:
    """Resolve areas from entity registry and fallback to device registry."""
    area_office = create_area(hass, "Office")
    area_bedroom = create_area(hass, "Bedroom")

    p_entity_area = setup_mock_media_player(hass, "p_entity", area_id=area_office.id)
    p_device_area = setup_mock_media_player(hass, "p_device", device_area_id=area_bedroom.id)
    p_override = setup_mock_media_player(
        hass,
        "p_override",
        device_area_id=area_bedroom.id,
    )
    er.async_get(hass).async_update_entity(
        p_override,
        name="Override Speaker",
        area_id=area_office.id,
    )
    p_unassigned = setup_mock_media_player(hass, "p_unassigned")
    p_missing = "media_player.does_not_exist"

    controller = VolumeController(
        hass,
        "entry_1",
        [p_entity_area, p_device_area, p_override, p_unassigned, p_missing],
        SpeakerOwnershipRegistry(),
    )

    assert controller.resolve_player_area(p_entity_area) == area_office.id
    assert controller.resolve_player_area(p_device_area) == area_bedroom.id
    assert controller.resolve_player_area(p_override) == area_office.id
    assert controller.resolve_player_area(p_unassigned) is None
    assert controller.resolve_player_area(p_missing) is None

    assert controller.resolve_player_areas() == {
        area_office.id: [p_entity_area, p_override],
        area_bedroom.id: [p_device_area],
    }
    assert controller.get_players_in_area(area_office.id) == [p_entity_area, p_override]
    assert controller.get_players_in_area(None) == []

    missing, unassigned = controller.get_missing_and_unassigned_players()
    assert missing == [p_missing]
    assert unassigned == [p_unassigned]

    assert controller.is_player_available(p_entity_area) is True
    assert controller.is_player_available(p_missing) is False
    hass.states.async_set(p_unassigned, STATE_UNAVAILABLE)
    assert controller.is_player_available(p_unassigned) is False
    hass.states.async_set(p_unassigned, STATE_UNKNOWN)
    assert controller.is_player_available(p_unassigned) is False

    non_groupable = setup_mock_media_player(
        hass,
        "p_nongroup",
        supported_features=int(MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.VOLUME_SET),
    )
    assert controller.is_player_groupable(p_entity_area) is True
    assert controller.is_player_groupable(non_groupable) is False
    assert controller.is_player_groupable(p_missing) is False


async def test_start_session_leader_join_and_initial_routing(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Start session elects leader in active area, joins groupable members, and routes volumes."""
    area_a = create_area(hass, "Man Cave")
    area_b = create_area(hass, "Kitchen")
    area_c = create_area(hass, "Den")

    p_b = setup_mock_media_player(hass, "kitchen", area_id=area_b.id, volume_level=0.5)
    p_a = setup_mock_media_player(
        hass,
        "man_cave",
        area_id=area_a.id,
        volume_level=0.25,
        is_volume_muted=True,
    )
    p_c_nongroup = setup_mock_media_player(
        hass,
        "den_speaker",
        area_id=area_c.id,
        volume_level=0.6,
        supported_features=int(MediaPlayerEntityFeature.VOLUME_SET),
    )
    p_offline = setup_mock_media_player(
        hass,
        "offline",
        area_id=area_b.id,
        state=STATE_UNAVAILABLE,
    )

    ownership = SpeakerOwnershipRegistry()
    controller = VolumeController(
        hass,
        "entry_1",
        [p_b, p_a, p_c_nongroup, p_offline],
        ownership,
        volume_ramp_ms=0,
    )

    # Leader should be p_a because it is in active_area_id (area_a), even though p_b is first
    leader = await controller.async_start_session(area_a.id, fallback_volume=0.45)
    assert leader == p_a
    assert controller.is_active is True
    assert controller.leader_player == p_a
    assert controller.active_players == [p_a]
    assert controller.grouped_players == [p_a, p_b]
    assert controller.current_area_id == area_a.id
    assert controller.current_volume == 0.45

    # Join called only with groupable available members (excluding non-groupable & offline)
    assert len(media_player_calls.join) == 1
    assert media_player_calls.join[0].data == {
        "entity_id": p_a,
        "group_members": [p_b],
    }

    # Active speaker unmuted and set to fallback_volume=0.45; non-active set to 0.0
    assert [c.data for c in _calls_for(media_player_calls.volume_mute, p_a)] == [
        {"entity_id": p_a, "is_volume_muted": False}
    ]
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.45
    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.0
    assert _calls_for(media_player_calls.volume_set, p_c_nongroup)[-1].data["volume_level"] == 0.0
    assert _calls_for(media_player_calls.volume_set, p_offline) == []


async def test_start_session_volume_precedence_and_no_players(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Verify target volume precedence and None return when no players are available."""
    area_a = create_area(hass, "Room A")
    p_a = setup_mock_media_player(hass, "room_a", area_id=area_a.id, volume_level=0.22)
    ownership = SpeakerOwnershipRegistry()

    controller = VolumeController(hass, "entry_1", [p_a], ownership, volume_ramp_ms=0)
    # Without fallback_volume or remembered_volumes, uses snapshot volume (0.22)
    await controller.async_start_session(area_a.id)
    assert controller.current_volume == 0.22
    await controller.async_end_session()

    # With remembered_volumes, remembered takes precedence over fallback_volume
    controller.set_remembered_volumes({area_a.id: 0.65})
    await controller.async_start_session(area_a.id, fallback_volume=0.40)
    assert controller.current_volume == 0.65
    await controller.async_end_session()

    # Without snapshot volume, fallback, or remembered, uses DEFAULT_VOLUME_LEVEL
    hass.states.async_set(
        p_a,
        "idle",
        {"supported_features": int(GROUPABLE_FEATURES)},
    )
    controller.set_remembered_volumes({})
    await controller.async_start_session(area_a.id)
    assert controller.current_volume == DEFAULT_VOLUME_LEVEL
    await controller.async_end_session()

    # When all players unavailable, returns None
    hass.states.async_set(p_a, STATE_UNAVAILABLE)
    assert await controller.async_start_session(area_a.id) is None
    assert controller.is_active is False


async def test_transition_instant_group_drift_and_remembered_volume(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Instant transition swaps volumes, fixes group drift, and restores remembered volumes."""
    area_a = create_area(hass, "Room A")
    area_b = create_area(hass, "Room B")
    area_c = create_area(hass, "Room C")

    p_a = setup_mock_media_player(hass, "p_a", area_id=area_a.id, volume_level=0.3)
    p_b = setup_mock_media_player(hass, "p_b", area_id=area_b.id, volume_level=0.3)
    p_c = setup_mock_media_player(hass, "p_c", area_id=area_c.id, volume_level=0.3)

    controller = VolumeController(
        hass,
        "entry_1",
        [p_a, p_b, p_c],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
    )
    await controller.async_start_session(area_a.id, fallback_volume=0.30)

    # Adjust Room A volume to 0.55 so it is remembered
    await controller.async_set_active_volume(0.55)
    assert controller.remembered_volumes == {area_a.id: 0.55}

    # Simulate group drift: leader p_a only reports [p_a, p_b] (p_c drifted out)
    hass.states.async_set(
        p_a,
        "playing",
        {
            "volume_level": 0.55,
            "is_volume_muted": False,
            "supported_features": int(GROUPABLE_FEATURES),
            "group_members": [p_a, p_b],
        },
    )
    hass.states.async_set(
        p_b,
        "playing",
        {
            "volume_level": 0.0,
            "is_volume_muted": False,
            "supported_features": int(GROUPABLE_FEATURES),
        },
    )

    media_player_calls.join.clear()
    media_player_calls.volume_set.clear()

    # Transition to Room B (no remembered volume -> uses current_volume 0.55)
    active = await controller.async_transition_to_area(area_b.id)
    assert active == [p_b]
    assert controller.current_area_id == area_b.id
    assert controller.current_volume == 0.55

    # Group drift triggered re-join for p_c
    assert len(media_player_calls.join) == 1
    assert media_player_calls.join[0].data == {"entity_id": p_a, "group_members": [p_c]}

    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.55
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.0

    # Set Room B volume lower (0.20) then return to Room A -> Room A restores 0.55
    await controller.async_set_active_volume(0.20)
    hass.states.async_set(
        p_b,
        "playing",
        {"volume_level": 0.20, "supported_features": int(GROUPABLE_FEATURES)},
    )
    await controller.async_transition_to_area(area_a.id)
    assert controller.current_volume == 0.55
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.55
    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.0


async def test_transition_stepped_crossfade_and_cancellation(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Stepped crossfade emits progressive steps and cancels prior in-flight ramp."""
    area_a = create_area(hass, "Room A")
    area_b = create_area(hass, "Room B")
    area_c = create_area(hass, "Room C")

    p_a = setup_mock_media_player(hass, "p_a", area_id=area_a.id, volume_level=0.4)
    p_b = setup_mock_media_player(hass, "p_b", area_id=area_b.id, volume_level=0.4)
    p_c = setup_mock_media_player(hass, "p_c", area_id=area_c.id, volume_level=0.4)

    controller = VolumeController(
        hass,
        "entry_1",
        [p_a, p_b, p_c],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=200,
    )
    await controller.async_start_session(area_a.id, fallback_volume=0.6)
    hass.states.async_set(
        p_a,
        "playing",
        {"volume_level": 0.6, "supported_features": int(GROUPABLE_FEATURES)},
    )
    hass.states.async_set(
        p_b,
        "playing",
        {"volume_level": 0.0, "supported_features": int(GROUPABLE_FEATURES)},
    )

    media_player_calls.volume_set.clear()
    await controller.async_transition_to_area(area_b.id)

    b_vols = [c.data["volume_level"] for c in _calls_for(media_player_calls.volume_set, p_b)]
    a_vols = [c.data["volume_level"] for c in _calls_for(media_player_calls.volume_set, p_a)]
    assert len(b_vols) >= 2
    assert len(a_vols) >= 2
    assert b_vols == sorted(b_vols)
    assert b_vols[-1] == 0.6
    assert a_vols == sorted(a_vols, reverse=True)
    assert a_vols[-1] == 0.0

    # Test cancelling an in-flight ramp cleanly with a new transition
    controller.update_options(volume_ramp_ms=800)
    hass.states.async_set(
        p_b,
        "playing",
        {"volume_level": 0.6, "supported_features": int(GROUPABLE_FEATURES)},
    )
    first_task = asyncio.create_task(controller.async_transition_to_area(area_a.id))
    await asyncio.sleep(0.02)
    second_result = await controller.async_transition_to_area(area_c.id)
    await first_task

    assert second_result == [p_c]
    assert controller.active_players == [p_c]
    assert _calls_for(media_player_calls.volume_set, p_c)[-1].data["volume_level"] == 0.6
    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.0

    # Muting a speaker mid-fade must not let later steps raise it or strand the other room.
    media_player_calls.volume_set.clear()
    controller.update_options(volume_ramp_ms=200)
    transition = asyncio.create_task(controller.async_transition_to_area(area_a.id))
    async with asyncio.timeout(1):
        while not _calls_for(media_player_calls.volume_set, p_a):
            await asyncio.sleep(0)
    await controller.async_set_player_muted(p_a, True)
    assert await transition == []
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.0
    assert _calls_for(media_player_calls.volume_set, p_c)[-1].data["volume_level"] == 0.0


async def test_unmapped_room_and_away_behaviors(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Verify keep_last, silence_all, and is_away=True transition behaviors."""
    area_a = create_area(hass, "Office")
    area_hallway = create_area(hass, "Hallway")

    p_a = setup_mock_media_player(hass, "office", area_id=area_a.id, volume_level=0.4)
    controller = VolumeController(
        hass,
        "entry_1",
        [p_a],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        unmapped_room_behavior=UNMAPPED_KEEP_LAST,
    )
    await controller.async_start_session(area_a.id, fallback_volume=0.4)
    media_player_calls.volume_set.clear()

    # keep_last leaves p_a active and sends no volume_set calls
    assert await controller.async_transition_to_area(area_hallway.id) == [p_a]
    assert controller.active_players == [p_a]
    assert controller.current_area_id == area_a.id
    assert media_player_calls.volume_set == []

    # silence_all ramps p_a to 0.0 and clears active_players
    controller.update_options(unmapped_room_behavior=UNMAPPED_SILENCE_ALL)
    assert await controller.async_transition_to_area(area_hallway.id) == []
    assert controller.active_players == []
    assert controller.current_area_id == area_hallway.id
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.0

    # Return to Office, then trigger is_away=True
    await controller.async_transition_to_area(area_a.id)
    assert controller.active_players == [p_a]
    media_player_calls.volume_set.clear()

    assert await controller.async_transition_to_area(None, is_away=True) == []
    assert controller.active_players == []
    assert controller.current_area_id is None
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.0


async def test_echo_suppression_external_volume_and_mute(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Echo suppression ignores own writes while capturing genuine external volume changes."""
    area_a = create_area(hass, "Office")
    area_b = create_area(hass, "Kitchen")
    p_a = setup_mock_media_player(hass, "office", area_id=area_a.id, volume_level=0.35)
    p_b = setup_mock_media_player(hass, "kitchen", area_id=area_b.id, volume_level=0.35)

    controller = VolumeController(
        hass,
        "entry_1",
        [p_a, p_b],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
    )
    await controller.async_start_session(area_a.id, fallback_volume=0.40)

    # Echo from start_session write (0.40) is suppressed within tolerance & window
    assert controller.handle_external_volume_change(p_a, 0.40) is None
    assert controller.handle_external_volume_change(p_a, 0.41) is None

    # External change well outside tolerance updates current_volume & remembered_volumes
    assert controller.handle_external_volume_change(p_a, 0.72) == 0.72
    assert controller.current_volume == 0.72
    assert controller.remembered_volumes == {area_a.id: 0.72}

    # Change on inactive speaker is ignored
    assert controller.handle_external_volume_change(p_b, 0.5) is None

    # After echo suppression window expires, matching value is accepted
    await controller.async_set_active_volume(1.25)  # clamped to 1.0
    assert controller.current_volume == 1.0
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 1.0
    assert controller.handle_external_volume_change(p_a, 1.0) is None

    with patch(
        "custom_components.bermuda_music.volume_controller.time.monotonic",
        return_value=1e12,
    ):
        assert controller.handle_external_volume_change(p_a, 0.85) == 0.85
        assert controller.remembered_volumes[area_a.id] == 0.85

    # Mute writes only to active_players
    media_player_calls.volume_mute.clear()
    await controller.async_set_active_mute(True)
    assert [c.data for c in media_player_calls.volume_mute] == [
        {"entity_id": p_a, "is_volume_muted": True}
    ]


async def test_member_available_mid_session(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Unavailable member reconnecting mid-session is joined and routed appropriately."""
    area_a = create_area(hass, "Office")
    area_b = create_area(hass, "Bedroom")

    p_a = setup_mock_media_player(hass, "office_1", area_id=area_a.id, volume_level=0.4)
    p_a2 = setup_mock_media_player(
        hass,
        "office_2",
        area_id=area_a.id,
        state=STATE_UNAVAILABLE,
        volume_level=0.8,
    )
    p_b = setup_mock_media_player(
        hass,
        "bedroom",
        area_id=area_b.id,
        state=STATE_UNAVAILABLE,
        volume_level=0.7,
    )

    controller = VolumeController(
        hass,
        "entry_1",
        [p_a, p_a2, p_b],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
    )
    await controller.async_start_session(area_a.id, fallback_volume=0.45)
    assert controller.grouped_players == [p_a]
    assert controller.active_players == [p_a]

    # p_a2 (in current active area) comes online
    hass.states.async_set(
        p_a2,
        "idle",
        {
            "volume_level": 0.8,
            "is_volume_muted": True,
            "supported_features": int(GROUPABLE_FEATURES),
        },
    )
    media_player_calls.join.clear()
    media_player_calls.volume_set.clear()
    media_player_calls.volume_mute.clear()

    await controller.async_handle_member_available(p_a2)
    assert p_a2 in controller.grouped_players
    assert p_a2 in controller.active_players
    assert media_player_calls.join[0].data == {"entity_id": p_a, "group_members": [p_a2]}
    assert _calls_for(media_player_calls.volume_mute, p_a2)[0].data["is_volume_muted"] is False
    assert _calls_for(media_player_calls.volume_set, p_a2)[-1].data["volume_level"] == 0.45

    # p_b (in inactive area) comes online -> joined and silenced to 0.0
    hass.states.async_set(
        p_b,
        "idle",
        {
            "volume_level": 0.7,
            "is_volume_muted": False,
            "supported_features": int(GROUPABLE_FEATURES),
        },
    )
    media_player_calls.join.clear()
    media_player_calls.volume_set.clear()

    await controller.async_handle_member_available(p_b)
    assert p_b in controller.grouped_players
    assert p_b not in controller.active_players
    assert media_player_calls.join[0].data == {"entity_id": p_a, "group_members": [p_b]}
    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.0


async def test_leader_unavailable_failover_and_total_loss(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Leader loss elects a new leader preferring current area and re-joins remaining members."""
    area_a = create_area(hass, "Office")
    area_b = create_area(hass, "Kitchen")

    p_a1 = setup_mock_media_player(hass, "office_1", area_id=area_a.id, volume_level=0.4)
    p_b = setup_mock_media_player(hass, "kitchen", area_id=area_b.id, volume_level=0.4)
    p_a2 = setup_mock_media_player(hass, "office_2", area_id=area_a.id, volume_level=0.4)

    controller = VolumeController(
        hass,
        "entry_1",
        [p_a1, p_b, p_a2],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
    )
    assert await controller.async_start_session(area_a.id) == p_a1

    # Leader p_a1 goes unavailable -> should prefer p_a2 (in area_a) over p_b
    hass.states.async_set(p_a1, STATE_UNAVAILABLE)
    media_player_calls.join.clear()

    new_leader = await controller.async_handle_leader_unavailable()
    assert new_leader == p_a2
    assert controller.leader_player == p_a2
    assert controller.grouped_players == [p_a2, p_b]
    assert controller.active_players == [p_a2]
    assert media_player_calls.join[0].data == {"entity_id": p_a2, "group_members": [p_b]}

    # If remaining speakers also go unavailable, session ends gracefully
    hass.states.async_set(p_a2, STATE_UNAVAILABLE)
    hass.states.async_set(p_b, STATE_UNAVAILABLE)
    assert await controller.async_handle_leader_unavailable() is None
    assert controller.is_active is False
    assert controller.leader_player is None


async def test_multi_instance_speaker_contention(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Two controllers sharing SpeakerOwnershipRegistry do not steal owned speakers."""
    area_a = create_area(hass, "Room A")
    area_b = create_area(hass, "Room B")

    p_shared = setup_mock_media_player(hass, "shared", area_id=area_a.id, volume_level=0.4)
    p_other = setup_mock_media_player(hass, "other", area_id=area_b.id, volume_level=0.4)

    ownership = SpeakerOwnershipRegistry()
    ctrl_1 = VolumeController(hass, "entry_1", [p_shared], ownership, volume_ramp_ms=0)
    ctrl_2 = VolumeController(
        hass,
        "entry_2",
        [p_shared, p_other],
        ownership,
        volume_ramp_ms=0,
    )

    assert await ctrl_1.async_start_session(area_a.id) == p_shared
    assert ownership.owner_of(p_shared) == "entry_1"

    # ctrl_2 cannot claim p_shared, so it uses only p_other
    assert await ctrl_2.async_start_session(area_a.id) == p_other
    assert ctrl_2.grouped_players == [p_other]
    assert ctrl_2.active_players == []

    # A mute in the second session cannot silence the first session's speaker.
    media_player_calls.volume_set.clear()
    await ctrl_2.async_set_player_muted(p_shared, True)
    await ctrl_2.async_transition_to_area(area_b.id)
    assert not _calls_for(media_player_calls.volume_set, p_shared)
    await ctrl_2.async_set_player_muted(p_shared, False)

    # Ending ctrl_1 releases p_shared so ctrl_2 can pick it up on reconnect/transition
    await ctrl_1.async_end_session()
    assert ownership.owner_of(p_shared) is None
    await ctrl_2.async_handle_member_available(p_shared)
    assert ownership.owner_of(p_shared) == "entry_2"
    assert p_shared in ctrl_2.grouped_players


async def test_end_session_and_crash_recovery(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """End session stops, unjoins, restores snapshots, and crash recovery restores on restart."""
    area_a = create_area(hass, "Office")
    area_b = create_area(hass, "Bedroom")

    p_a = setup_mock_media_player(
        hass,
        "office",
        area_id=area_a.id,
        volume_level=0.28,
        is_volume_muted=False,
    )
    p_b = setup_mock_media_player(
        hass,
        "bedroom",
        area_id=area_b.id,
        volume_level=0.62,
        is_volume_muted=True,
    )

    ownership = SpeakerOwnershipRegistry()
    ctrl = VolumeController(
        hass,
        "entry_recover",
        [p_a, p_b],
        ownership,
        volume_ramp_ms=0,
        restore_volumes_on_stop=True,
    )
    await ctrl.async_start_session(area_a.id, fallback_volume=0.5)

    # Simulate unclean shutdown: fresh controller recovers persisted snapshots
    fresh_ctrl = VolumeController(
        hass,
        "entry_recover",
        [p_a, p_b],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        restore_volumes_on_stop=True,
    )
    media_player_calls.volume_set.clear()
    media_player_calls.volume_mute.clear()

    assert await fresh_ctrl.async_recover_snapshots() is True
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.28
    assert _calls_for(media_player_calls.volume_mute, p_a)[-1].data["is_volume_muted"] is False
    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.62
    assert _calls_for(media_player_calls.volume_mute, p_b)[-1].data["is_volume_muted"] is True
    # Store was cleared so second recovery is a no-op
    assert await fresh_ctrl.async_recover_snapshots() is False

    # Now test clean async_end_session on original controller
    media_player_calls.media_stop.clear()
    media_player_calls.unjoin.clear()
    media_player_calls.volume_set.clear()
    media_player_calls.volume_mute.clear()

    await ctrl.async_end_session(stop_leader=True)

    assert len(media_player_calls.media_stop) == 1
    assert media_player_calls.media_stop[0].data == {"entity_id": p_a}
    assert [c.data for c in media_player_calls.unjoin] == [{"entity_id": p_b}]
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.28
    assert _calls_for(media_player_calls.volume_set, p_b)[-1].data["volume_level"] == 0.62
    assert _calls_for(media_player_calls.volume_mute, p_b)[-1].data["is_volume_muted"] is True
    assert ownership.owner_of(p_a) is None
    assert ownership.owner_of(p_b) is None
    assert ctrl.is_active is False
    assert ctrl.leader_player is None
    assert ctrl.active_players == []
    assert ctrl.grouped_players == []
    # Store was cleared by async_end_session
    assert await fresh_ctrl.async_recover_snapshots() is False


async def test_end_session_single_member_skips_unjoin_and_no_restore(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Single-member session skips unjoin and respects restore_volumes_on_stop=False."""
    area_a = create_area(hass, "Office")
    p_a = setup_mock_media_player(hass, "office", area_id=area_a.id, volume_level=0.3)

    ctrl = VolumeController(
        hass,
        "entry_single",
        [p_a],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        restore_volumes_on_stop=False,
    )
    await ctrl.async_start_session(area_a.id, fallback_volume=0.55)
    media_player_calls.volume_set.clear()
    media_player_calls.unjoin.clear()
    media_player_calls.media_stop.clear()

    await ctrl.async_end_session(stop_leader=True)
    assert len(media_player_calls.media_stop) == 1
    assert media_player_calls.unjoin == []
    assert media_player_calls.volume_set == []

    # Also verify get_missing_and_unassigned_players when entity is removed from registry
    ent_reg = er.async_get(hass)
    ent_reg.async_remove(p_a)
    hass.states.async_remove(p_a)
    missing, unassigned = ctrl.get_missing_and_unassigned_players()
    assert missing == [p_a]
    assert unassigned == []


async def test_inactive_noop_multi_speaker_room_and_recovery_no_restore(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Verify inactive transition no-op, multi-speaker rooms, and recovery without restore."""
    area_a = create_area(hass, "Office")
    area_b = create_area(hass, "Living Room")
    p_a = setup_mock_media_player(hass, "office", area_id=area_a.id, volume_level=0.3)
    p_b1 = setup_mock_media_player(hass, "lr_left", area_id=area_b.id, volume_level=0.4)
    p_b2 = setup_mock_media_player(hass, "lr_right", area_id=area_b.id, volume_level=0.4)

    ctrl = VolumeController(
        hass,
        "entry_multi",
        [p_a, p_b1, p_b2],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        restore_volumes_on_stop=False,
    )
    # Inactive transition is a no-op
    assert await ctrl.async_transition_to_area(area_b.id) == []

    await ctrl.async_start_session(area_a.id, fallback_volume=0.5)
    media_player_calls.volume_set.clear()

    active = await ctrl.async_transition_to_area(area_b.id)
    assert active == [p_b1, p_b2]
    assert _calls_for(media_player_calls.volume_set, p_b1)[-1].data["volume_level"] == 0.5
    assert _calls_for(media_player_calls.volume_set, p_b2)[-1].data["volume_level"] == 0.5
    assert _calls_for(media_player_calls.volume_set, p_a)[-1].data["volume_level"] == 0.0

    # Recovery with restore_volumes_on_stop=False clears store without calling volume_set
    fresh_ctrl = VolumeController(
        hass,
        "entry_multi",
        [p_a, p_b1, p_b2],
        SpeakerOwnershipRegistry(),
        restore_volumes_on_stop=False,
    )
    media_player_calls.volume_set.clear()
    assert await fresh_ctrl.async_recover_snapshots() is True
    assert media_player_calls.volume_set == []
    assert await fresh_ctrl.async_recover_snapshots() is False


async def test_floor_media_players_combined_routing_and_restore(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Floor players are active across any area on that floor and silent on other floors."""
    floor_1 = create_floor(hass, "Downstairs", level=1)
    floor_2 = create_floor(hass, "Upstairs", level=2)

    area_living = create_area(hass, "Living Room", floor_id=floor_1.floor_id)
    area_hall_down = create_area(hass, "Downstairs Hall", floor_id=floor_1.floor_id)
    area_bedroom = create_area(hass, "Master Bedroom", floor_id=floor_2.floor_id)

    p_living = setup_mock_media_player(hass, "living", area_id=area_living.id, volume_level=0.3)
    p_bedroom = setup_mock_media_player(hass, "bedroom", area_id=area_bedroom.id, volume_level=0.4)
    # Floor-only player has no HA area assigned -> must NOT trigger unassigned repair
    p_floor_down = setup_mock_media_player(hass, "downstairs_sub", volume_level=0.25)

    controller = VolumeController(
        hass,
        "entry_floor",
        [p_living, p_bedroom],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        floor_media_players={floor_1.floor_id: [p_floor_down]},
    )

    assert controller.all_managed_players == [p_living, p_bedroom, p_floor_down]
    assert controller.resolve_area_floor(area_living.id) == (floor_1.floor_id, "Downstairs")
    assert controller.resolve_area_floor(None) == (None, None)

    missing, unassigned = controller.get_missing_and_unassigned_players()
    assert missing == []
    assert unassigned == []

    # Living Room (Floor 1) -> both p_living (area) and p_floor_down (floor) are active
    assert controller.resolve_target_players_with_roles(area_living.id) == {
        p_living: ROLE_AREA,
        p_floor_down: ROLE_FLOOR,
    }
    leader = await controller.async_start_session(area_living.id, fallback_volume=0.5)
    assert leader == p_living
    assert controller.active_players == [p_living, p_floor_down]
    assert controller.grouped_players == [p_living, p_bedroom, p_floor_down]
    assert _calls_for(media_player_calls.volume_set, p_living)[-1].data["volume_level"] == 0.5
    assert _calls_for(media_player_calls.volume_set, p_floor_down)[-1].data["volume_level"] == 0.5
    assert _calls_for(media_player_calls.volume_set, p_bedroom)[-1].data["volume_level"] == 0.0

    # Move to Downstairs Hall (Floor 1, no direct area player) -> p_floor_down stays ON
    media_player_calls.volume_set.clear()
    active = await controller.async_transition_to_area(area_hall_down.id)
    assert active == [p_floor_down]
    assert _calls_for(media_player_calls.volume_set, p_living)[-1].data["volume_level"] == 0.0

    # Move to Master Bedroom (Floor 2) -> p_floor_down turns off, p_bedroom turns on
    media_player_calls.volume_set.clear()
    active = await controller.async_transition_to_area(area_bedroom.id)
    assert active == [p_bedroom]
    assert _calls_for(media_player_calls.volume_set, p_floor_down)[-1].data["volume_level"] == 0.0
    assert _calls_for(media_player_calls.volume_set, p_bedroom)[-1].data["volume_level"] == 0.5

    # End session restores floor player snapshot (0.25) and unjoins it
    media_player_calls.volume_set.clear()
    media_player_calls.unjoin.clear()
    await controller.async_end_session()
    assert _calls_for(media_player_calls.volume_set, p_floor_down)[-1].data["volume_level"] == 0.25
    assert {"entity_id": p_floor_down} in [c.data for c in media_player_calls.unjoin]

    # Missing floor player is still caught by get_missing_and_unassigned_players
    controller.update_options(
        floor_media_players={floor_1.floor_id: [p_floor_down, "media_player.missing_floor"]}
    )
    missing, unassigned = controller.get_missing_and_unassigned_players()
    assert missing == ["media_player.missing_floor"]
    assert unassigned == []


async def test_area_backup_players_and_role_precedence(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Backup player routes unmapped areas and is ignored when a direct player exists."""
    floor_1 = create_floor(hass, "Main", level=1)
    area_office = create_area(hass, "Office", floor_id=floor_1.floor_id)
    area_hallway = create_area(hass, "Hallway", floor_id=floor_1.floor_id)
    area_closet = create_area(hass, "Closet")

    p_office = setup_mock_media_player(hass, "office", area_id=area_office.id, volume_level=0.35)
    # p_office is ALSO listed as a floor player for floor_1 -> ROLE_AREA must win in Office
    controller = VolumeController(
        hass,
        "entry_backup",
        [p_office],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        floor_media_players={floor_1.floor_id: [p_office]},
        area_backup_players={
            area_office.id: p_office,  # ignored because Office has a direct player
            area_closet.id: p_office,  # used because Closet has no direct player
        },
    )

    assert controller.resolve_target_players_with_roles(area_office.id) == {p_office: ROLE_AREA}
    assert controller.resolve_target_players_with_roles(area_hallway.id) == {p_office: ROLE_FLOOR}
    assert controller.resolve_target_players_with_roles(area_closet.id) == {p_office: ROLE_BACKUP}

    await controller.async_start_session(area_closet.id, fallback_volume=0.4)
    assert controller.active_players == [p_office]
    assert _calls_for(media_player_calls.volume_set, p_office)[-1].data["volume_level"] == 0.4


async def test_compute_room_allocations_idle_active_away_and_keep_last(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """compute_room_allocations returns accurate live/projected data in all modes."""
    floor_1 = create_floor(hass, "Ground", level=1)
    area_office = create_area(hass, "Office", floor_id=floor_1.floor_id)
    area_kitchen = create_area(hass, "Kitchen", floor_id=floor_1.floor_id)
    area_hallway = create_area(hass, "Hallway")  # no floor, no speaker

    p_office = setup_mock_media_player(
        hass, "office", name="Office Speaker", area_id=area_office.id, volume_level=0.30
    )
    p_kitchen = setup_mock_media_player(
        hass, "kitchen", name="Kitchen Speaker", area_id=area_kitchen.id, volume_level=0.50
    )
    p_floor = setup_mock_media_player(hass, "ground_sub", name="Ground Sub", volume_level=0.20)

    controller = VolumeController(
        hass,
        "entry_alloc",
        [p_office, p_kitchen],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        unmapped_room_behavior=UNMAPPED_KEEP_LAST,
        floor_media_players={floor_1.floor_id: [p_floor]},
        area_backup_players={},
    )
    controller.set_remembered_volumes({area_office.id: 0.42})

    # 1. Idle state while user is in Office -> projects Office + Ground Sub at 0.42
    idle_alloc = controller.compute_room_allocations(area_office.id, is_away=False)
    by_id = {item["entity_id"]: item for item in idle_alloc}
    assert by_id[p_office] == {
        "entity_id": p_office,
        "name": "Office Speaker",
        "area_id": area_office.id,
        "area_name": "Office",
        "floor_ids": [],
        "floor_names": [],
        "role": ROLE_AREA,
        "will_play": True,
        "target_volume": 0.42,
        "current_volume": 0.30,
        "available": True,
        "is_active": False,
        "muted": False,
    }
    assert by_id[p_floor] == {
        "entity_id": p_floor,
        "name": "Ground Sub",
        "area_id": None,
        "area_name": None,
        "floor_ids": [floor_1.floor_id],
        "floor_names": ["Ground"],
        "role": ROLE_FLOOR,
        "will_play": True,
        "target_volume": 0.42,
        "current_volume": 0.20,
        "available": True,
        "is_active": False,
        "muted": False,
    }
    assert by_id[p_kitchen]["role"] == ROLE_INACTIVE
    assert by_id[p_kitchen]["will_play"] is False
    assert by_id[p_kitchen]["target_volume"] == 0.0
    assert by_id[p_kitchen]["is_active"] is False

    # 2. Active session -> is_active becomes True for active speakers
    await controller.async_start_session(area_office.id)
    active_alloc = controller.compute_room_allocations(area_office.id, is_away=False)
    active_by_id = {item["entity_id"]: item for item in active_alloc}
    assert active_by_id[p_office]["is_active"] is True
    assert active_by_id[p_floor]["is_active"] is True
    assert active_by_id[p_kitchen]["is_active"] is False

    # 3. Unmapped hallway in keep_last mode -> reflects last active players still playing
    keep_last_alloc = controller.compute_room_allocations(area_hallway.id, is_away=False)
    kl_by_id = {item["entity_id"]: item for item in keep_last_alloc}
    assert kl_by_id[p_office]["will_play"] is True
    assert kl_by_id[p_office]["is_active"] is True
    assert kl_by_id[p_floor]["will_play"] is True
    assert kl_by_id[p_floor]["is_active"] is True

    # 4. Away -> all speakers inactive and 0.0
    await controller.async_transition_to_area(None, is_away=True)
    away_alloc = controller.compute_room_allocations(None, is_away=True)
    assert all(
        item["role"] == ROLE_INACTIVE
        and item["will_play"] is False
        and item["target_volume"] == 0.0
        and item["is_active"] is False
        for item in away_alloc
    )


async def test_per_player_mute_idle_start_transition_and_reconnect(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Muted area and floor speakers stay silent across idle, start, transitions, and reconnect."""
    floor_1 = create_floor(hass, "Downstairs", level=1)
    area_office = create_area(hass, "Office", floor_id=floor_1.floor_id)
    area_kitchen = create_area(hass, "Kitchen", floor_id=floor_1.floor_id)

    p_office = setup_mock_media_player(hass, "office", area_id=area_office.id, volume_level=0.35)
    p_kitchen = setup_mock_media_player(hass, "kitchen", area_id=area_kitchen.id, volume_level=0.40)
    p_floor = setup_mock_media_player(
        hass,
        "downstairs_sub",
        volume_level=0.25,
        state=STATE_UNAVAILABLE,
    )

    controller = VolumeController(
        hass,
        "entry_mute_idle",
        [p_office, p_kitchen],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        unmapped_room_behavior=UNMAPPED_KEEP_LAST,
        floor_media_players={floor_1.floor_id: [p_floor]},
    )

    # Mute both p_office (area) and p_floor (floor) while idle
    await controller.async_set_player_muted(p_office, True)
    await controller.async_set_player_muted(p_floor, True)
    assert controller.muted_players == {p_office, p_floor}

    alloc = {
        item["entity_id"]: item
        for item in controller.compute_room_allocations(area_office.id, is_away=False)
    }
    assert alloc[p_office]["muted"] is True
    assert alloc[p_office]["will_play"] is False
    assert alloc[p_office]["is_active"] is False
    assert alloc[p_office]["target_volume"] == 0.0
    assert alloc[p_floor]["muted"] is True
    assert alloc[p_floor]["will_play"] is False
    assert alloc[p_floor]["is_active"] is False
    assert alloc[p_floor]["target_volume"] == 0.0

    # Start session in Kitchen (not muted) -> Kitchen plays, muted floor stays 0.0
    hass.states.async_set(
        p_floor,
        "idle",
        {"volume_level": 0.25, "supported_features": int(GROUPABLE_FEATURES)},
    )
    media_player_calls.volume_set.clear()
    await controller.async_start_session(area_kitchen.id, fallback_volume=0.50)
    assert controller.active_players == [p_kitchen]
    assert _calls_for(media_player_calls.volume_set, p_kitchen)[-1].data["volume_level"] == 0.50
    assert _calls_for(media_player_calls.volume_set, p_floor)[-1].data["volume_level"] == 0.0
    assert _calls_for(media_player_calls.volume_set, p_office)[-1].data["volume_level"] == 0.0

    # Transition to Office where both p_office and p_floor are muted -> Kitchen must silence!
    media_player_calls.volume_set.clear()
    active = await controller.async_transition_to_area(area_office.id)
    assert active == []
    assert controller.active_players == []
    assert controller.current_area_id == area_office.id
    assert _calls_for(media_player_calls.volume_set, p_kitchen)[-1].data["volume_level"] == 0.0

    # If a muted speaker in active area reconnects mid-session, it stays at 0.0
    hass.states.async_set(p_office, STATE_UNAVAILABLE)
    hass.states.async_set(
        p_office,
        "idle",
        {"volume_level": 0.60, "supported_features": int(GROUPABLE_FEATURES)},
    )
    media_player_calls.volume_set.clear()
    await controller.async_handle_member_available(p_office)
    assert p_office not in controller.active_players
    assert _calls_for(media_player_calls.volume_set, p_office)[-1].data["volume_level"] == 0.0


async def test_muted_floor_speaker_on_room_change_and_regroup(
    hass: HomeAssistant, media_player_calls: MediaPlayerCalls
) -> None:
    """Reassert silence even if the group restores volume without a state update."""
    floor = create_floor(hass, "Main")
    kitchen = create_area(hass, "Kitchen", floor_id=floor.floor_id)
    bedroom = create_area(hass, "Master Bedroom", floor_id=floor.floor_id)
    source = setup_mock_media_player(hass, "yummydoot", area_id=kitchen.id)
    target = setup_mock_media_player(hass, "sleepydoot", area_id=bedroom.id)
    house = setup_mock_media_player(hass, "house_audio", volume_level=0.0)
    controller = VolumeController(
        hass,
        "entry_mute_regroup",
        [source, target],
        SpeakerOwnershipRegistry(),
        floor_media_players={floor.floor_id: [house]},
        volume_ramp_ms=0,
    )
    await controller.async_set_player_muted(house, True)
    await controller.async_start_session(kitchen.id)
    media_player_calls.volume_set.clear()
    media_player_calls.join.clear()
    hass.states.async_set(
        source,
        "playing",
        {**hass.states.get(source).attributes, "group_members": [source, target]},
    )
    assert await controller.async_transition_to_area(bedroom.id) == [target]
    assert media_player_calls.join[0].data["group_members"] == [house]
    assert _calls_for(media_player_calls.volume_set, source)[-1].data["volume_level"] == 0.0
    assert _calls_for(media_player_calls.volume_set, target)[-1].data["volume_level"] == 0.4
    assert _calls_for(media_player_calls.volume_set, house)[-1].data["volume_level"] == 0.0

    # A normal transition without regrouping should enforce the same mute.
    hass.states.async_set(
        source,
        "playing",
        {**hass.states.get(source).attributes, "group_members": [source, target, house]},
    )
    media_player_calls.volume_set.clear()
    assert await controller.async_transition_to_area(kitchen.id) == [source]
    assert _calls_for(media_player_calls.volume_set, house)[-1].data["volume_level"] == 0.0

    # The floor speaker can lead the rebuilt group without becoming audible.
    media_player_calls.volume_set.clear()
    hass.states.async_set(source, STATE_UNAVAILABLE)
    assert await controller.async_handle_leader_unavailable() == house
    assert house not in controller.active_players
    assert _calls_for(media_player_calls.volume_set, house)[-1].data["volume_level"] == 0.0


async def test_per_player_mute_unmute_while_playing(
    hass: HomeAssistant,
    media_player_calls: MediaPlayerCalls,
) -> None:
    """Muting/unmuting mid-session immediately drops to 0.0 or restores target volume."""
    floor_1 = create_floor(hass, "Main", level=1)
    area_office = create_area(hass, "Office", floor_id=floor_1.floor_id)
    area_bedroom = create_area(hass, "Bedroom")

    p_office = setup_mock_media_player(hass, "office", area_id=area_office.id, volume_level=0.35)
    p_floor = setup_mock_media_player(hass, "main_floor", volume_level=0.20)
    p_bedroom = setup_mock_media_player(hass, "bedroom", area_id=area_bedroom.id, volume_level=0.30)

    controller = VolumeController(
        hass,
        "entry_mute_live",
        [p_office, p_bedroom],
        SpeakerOwnershipRegistry(),
        volume_ramp_ms=0,
        floor_media_players={floor_1.floor_id: [p_floor]},
    )
    controller.set_remembered_volumes({area_office.id: 0.48})
    await controller.async_start_session(area_office.id)
    assert controller.active_players == [p_office, p_floor]

    # Mute floor player mid-session -> immediately drops to 0.0 with echo suppression
    media_player_calls.volume_set.clear()
    await controller.async_set_player_muted(p_floor, True)
    assert controller.active_players == [p_office]
    assert _calls_for(media_player_calls.volume_set, p_floor)[-1].data["volume_level"] == 0.0
    assert controller.handle_external_volume_change(p_floor, 0.0) is None

    # Mute area player mid-session -> immediately drops to 0.0
    await controller.async_set_player_muted(p_office, True)
    assert controller.active_players == []
    assert _calls_for(media_player_calls.volume_set, p_office)[-1].data["volume_level"] == 0.0

    # Muting a grouped, inactive speaker enforces silence; unmuting it doesn't raise volume.
    media_player_calls.volume_set.clear()
    await controller.async_set_player_muted(p_bedroom, True)
    assert _calls_for(media_player_calls.volume_set, p_bedroom)[-1].data["volume_level"] == 0.0
    media_player_calls.volume_set.clear()
    await controller.async_set_player_muted(p_bedroom, False)
    assert p_bedroom not in controller.active_players
    assert _calls_for(media_player_calls.volume_set, p_bedroom) == []

    # Unmuting p_floor and p_office restores them to remembered volume 0.48
    await controller.async_set_player_muted(p_floor, False)
    assert p_floor in controller.active_players
    assert _calls_for(media_player_calls.volume_set, p_floor)[-1].data["volume_level"] == 0.48

    await controller.async_set_player_muted(p_office, False)
    assert p_office in controller.active_players
    assert _calls_for(media_player_calls.volume_set, p_office)[-1].data["volume_level"] == 0.48

    # Unmuting while away does not activate speakers
    await controller.async_transition_to_area(None, is_away=True)
    await controller.async_set_player_muted(p_office, True)
    media_player_calls.volume_set.clear()
    await controller.async_set_player_muted(p_office, False)
    assert controller.active_players == []
    assert _calls_for(media_player_calls.volume_set, p_office) == []
