"""Tests for single-sensor room resolution and dwell debouncing."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.bermuda_music.room_resolver import (
    RoomResolver,
    RoomState,
    is_state_away,
    resolve_area_from_state,
)
from homeassistant.core import HomeAssistant

from .conftest import create_area


async def _advance_time(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    seconds: float,
) -> None:
    """Advance Home Assistant's clock and process scheduled callbacks."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def test_resolve_area_priority_1_area_id(hass: HomeAssistant) -> None:
    """Priority 1 resolves canonical area from the area_id attribute."""
    office = create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen Austin")

    hass.states.async_set(
        "sensor.ble_area",
        "Kitchen Austin",
        {"area_id": office.id, "area_name": kitchen.name},
    )
    state = hass.states.get("sensor.ble_area")

    assert resolve_area_from_state(hass, state) == (office.id, "Man Cave")


def test_resolve_area_priority_2_area_name_and_area_attrs(hass: HomeAssistant) -> None:
    """Priority 2 matches area_name or area attributes case-insensitively."""
    living = create_area(hass, "Living Room")
    bedroom = create_area(hass, "Master Bedroom")

    hass.states.async_set(
        "sensor.ble_area_name",
        "something else",
        {"area_name": "living room"},
    )
    assert resolve_area_from_state(hass, hass.states.get("sensor.ble_area_name")) == (
        living.id,
        "Living Room",
    )

    hass.states.async_set(
        "sensor.ble_area_attr",
        "something else",
        {"area": bedroom.id.upper()},
    )
    assert resolve_area_from_state(hass, hass.states.get("sensor.ble_area_attr")) == (
        bedroom.id,
        "Master Bedroom",
    )


def test_resolve_area_priority_3_state_string(hass: HomeAssistant) -> None:
    """Priority 3 matches state string when no area attributes are present."""
    man_cave = create_area(hass, "Man Cave")

    hass.states.async_set("sensor.drew_current_area", "  man cave ")
    state = hass.states.get("sensor.drew_current_area")

    assert resolve_area_from_state(hass, state) == (man_cave.id, "Man Cave")


@pytest.mark.parametrize("raw_state", ["unknown", "unavailable", "none", "", "Away", "AWAY"])
def test_resolve_area_invalid_states_return_none(hass: HomeAssistant, raw_state: str) -> None:
    """Invalid or away state strings resolve to (None, None)."""
    create_area(hass, "Away")  # Even if an area were named Away, INVALID_AREA_STATES ignores it.
    hass.states.async_set("sensor.drew_current_area", raw_state)
    state = hass.states.get("sensor.drew_current_area")

    assert resolve_area_from_state(hass, state) == (None, None)
    assert resolve_area_from_state(hass, None) == (None, None)


def test_is_state_away(hass: HomeAssistant) -> None:
    """Test away detection from person entity and location sensor."""
    hass.states.async_set("sensor.loc", "Man Cave")
    hass.states.async_set("person.drew", "home")
    assert is_state_away(hass.states.get("sensor.loc"), hass.states.get("person.drew")) is False

    hass.states.async_set("person.drew", "not_home")
    assert is_state_away(hass.states.get("sensor.loc"), hass.states.get("person.drew")) is True

    hass.states.async_set("person.drew", "Work")
    assert is_state_away(hass.states.get("sensor.loc"), hass.states.get("person.drew")) is True

    for non_away in ("unknown", "unavailable", ""):
        hass.states.async_set("person.drew", non_away)
        assert is_state_away(hass.states.get("sensor.loc"), hass.states.get("person.drew")) is False

    hass.states.async_set("sensor.loc", "Away")
    assert is_state_away(hass.states.get("sensor.loc"), None) is True


async def test_async_start_resolves_immediately_without_dwell(hass: HomeAssistant) -> None:
    """async_start() resolves initial state immediately without waiting for dwell."""
    man_cave = create_area(hass, "Man Cave")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=5,
        on_room_change=changes.append,
    )

    initial = await resolver.async_start()
    try:
        assert initial == RoomState(
            area_id=man_cave.id,
            area_name="Man Cave",
            is_away=False,
            raw_state="Man Cave",
            source_entity="sensor.drew_current_area",
            pending_area_id=None,
        )
        assert resolver.current_state == initial
        assert changes == []
    finally:
        await resolver.async_stop()


async def test_room_change_commits_only_after_dwell(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Room change with dwell_seconds > 0 waits until dwell elapses before committing."""
    man_cave = create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen Austin")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=3,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    try:
        hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
        await hass.async_block_till_done()

        assert changes == []
        assert resolver.current_state.area_id == man_cave.id
        assert resolver.current_state.pending_area_id == kitchen.id

        await _advance_time(hass, freezer, 2.0)
        assert changes == []
        assert resolver.current_state.area_id == man_cave.id

        await _advance_time(hass, freezer, 1.5)
        assert len(changes) == 1
        assert changes[0] == RoomState(
            area_id=kitchen.id,
            area_name="Kitchen Austin",
            is_away=False,
            raw_state="Kitchen Austin",
            source_entity="sensor.drew_current_area",
            pending_area_id=None,
        )
        assert resolver.current_state == changes[0]
    finally:
        await resolver.async_stop()


async def test_doorway_bounce_back_cancels_pending_transition(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Returning to original room before dwell expires cancels transition without callback."""
    man_cave = create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen Austin")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=3,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    try:
        hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
        await hass.async_block_till_done()
        assert resolver.current_state.pending_area_id == kitchen.id

        await _advance_time(hass, freezer, 1.5)
        hass.states.async_set("sensor.drew_current_area", "Man Cave")
        await hass.async_block_till_done()

        assert resolver.current_state.area_id == man_cave.id
        assert resolver.current_state.pending_area_id is None

        await _advance_time(hass, freezer, 5.0)
        assert changes == []
        assert resolver.current_state.area_id == man_cave.id
    finally:
        await resolver.async_stop()


async def test_rapid_a_to_b_to_c_commits_only_c(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Rapid A -> B -> C within dwell cancels B and commits only C after C's dwell."""
    create_area(hass, "Room A")
    room_b = create_area(hass, "Room B")
    room_c = create_area(hass, "Room C")
    hass.states.async_set("sensor.drew_current_area", "Room A")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=3,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    try:
        hass.states.async_set("sensor.drew_current_area", "Room B")
        await hass.async_block_till_done()
        assert resolver.current_state.pending_area_id == room_b.id

        await _advance_time(hass, freezer, 2.0)
        hass.states.async_set("sensor.drew_current_area", "Room C")
        await hass.async_block_till_done()
        assert resolver.current_state.pending_area_id == room_c.id

        # 1.5s after C (3.5s after B): B's timer was cancelled, C has not hit 3s yet.
        await _advance_time(hass, freezer, 1.5)
        assert changes == []

        # 2.0s more -> 3.5s after C: C commits.
        await _advance_time(hass, freezer, 2.0)
        assert len(changes) == 1
        assert changes[0].area_id == room_c.id
        assert changes[0].area_name == "Room C"
        assert changes[0].pending_area_id is None
    finally:
        await resolver.async_stop()


async def test_dwell_zero_commits_immediately(hass: HomeAssistant) -> None:
    """dwell_seconds == 0 commits room transitions immediately."""
    create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen Austin")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=0,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    try:
        hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
        await hass.async_block_till_done()

        assert len(changes) == 1
        assert changes[0].area_id == kitchen.id
        assert resolver.current_state.area_id == kitchen.id

        # update_options dynamically updates dwell_seconds
        resolver.update_options(dwell_seconds=4)
        hass.states.async_set("sensor.drew_current_area", "Man Cave")
        await hass.async_block_till_done()
        assert len(changes) == 1
    finally:
        await resolver.async_stop()


async def test_person_not_home_commits_away_immediately_and_cancels_dwell(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """person_entity transitioning to not_home commits is_away=True immediately."""
    man_cave = create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen Austin")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("person.drew", "home")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        person_entity="person.drew",
        dwell_seconds=3,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    try:
        # Start a pending room transition
        hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
        await hass.async_block_till_done()
        assert resolver.current_state.area_id == man_cave.id
        assert resolver.current_state.pending_area_id == kitchen.id

        # Person leaves home -> immediate away, pending transition cancelled
        hass.states.async_set("person.drew", "not_home")
        await hass.async_block_till_done()

        assert len(changes) == 1
        assert changes[0] == RoomState(
            area_id=None,
            area_name=None,
            is_away=True,
            raw_state="Kitchen Austin",
            source_entity="sensor.drew_current_area",
            pending_area_id=None,
        )
        assert resolver.current_state == changes[0]

        # Advancing past dwell should not fire the cancelled room transition
        await _advance_time(hass, freezer, 5.0)
        assert len(changes) == 1

        # Returning home commits current room immediately
        hass.states.async_set("person.drew", "home")
        await hass.async_block_till_done()
        assert len(changes) == 2
        assert changes[1].area_id == kitchen.id
        assert changes[1].is_away is False
    finally:
        await resolver.async_stop()


async def test_location_sensor_away_triggers_is_away(hass: HomeAssistant) -> None:
    """location_sensor state 'Away' triggers immediate is_away=True."""
    create_area(hass, "Man Cave")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=3,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    try:
        hass.states.async_set("sensor.drew_current_area", "Away")
        await hass.async_block_till_done()

        assert len(changes) == 1
        assert changes[0].is_away is True
        assert changes[0].area_id is None
        assert changes[0].area_name is None
        assert changes[0].raw_state == "Away"
    finally:
        await resolver.async_stop()


async def test_async_stop_cancels_timer_and_unsubscribes(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """async_stop() cancels pending dwell timer and stops listening to events."""
    man_cave = create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen Austin")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    changes: list[RoomState] = []
    resolver = RoomResolver(
        hass,
        location_sensor="sensor.drew_current_area",
        dwell_seconds=3,
        on_room_change=changes.append,
    )

    await resolver.async_start()
    hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
    await hass.async_block_till_done()
    assert resolver.current_state.pending_area_id == kitchen.id

    await resolver.async_stop()
    assert resolver.current_state.pending_area_id is None
    assert resolver.current_state.area_id == man_cave.id

    # Advancing time should not commit cancelled timer
    await _advance_time(hass, freezer, 5.0)
    assert changes == []

    # Subsequent state changes should be ignored
    hass.states.async_set("sensor.drew_current_area", "Kitchen Austin")
    await hass.async_block_till_done()
    await _advance_time(hass, freezer, 5.0)
    assert changes == []
    assert resolver.current_state.area_id == man_cave.id
