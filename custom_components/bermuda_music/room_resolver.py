"""Single-sensor room resolution, away detection, and dwell debouncing."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.event import async_call_later, async_track_state_change_event

from .const import DEFAULT_DWELL_SECONDS, INVALID_AREA_STATES


@dataclass(frozen=True, slots=True)
class RoomState:
    """Resolved room and away state for a tracked listener."""

    area_id: str | None
    area_name: str | None
    is_away: bool
    raw_state: str | None
    source_entity: str
    pending_area_id: str | None = None


def _match_area(registry: ar.AreaRegistry, value: str) -> ar.AreaEntry | None:
    """Match a stripped area string case-insensitively against area id or name."""
    candidate = value.strip()
    lowered = candidate.lower()
    if lowered in INVALID_AREA_STATES:
        return None
    areas = registry.async_list_areas()
    for area in areas:
        if area.id.lower() == lowered:
            return area
    for area in areas:
        if area.name.lower() == lowered:
            return area
    return None


def resolve_area_from_state(
    hass: HomeAssistant,
    state: State | None,
) -> tuple[str | None, str | None]:
    """Resolve a Home Assistant state object to a canonical (area_id, area_name)."""
    if state is None:
        return (None, None)

    registry = ar.async_get(hass)

    # Priority 1: explicit area_id attribute
    raw_area_id = state.attributes.get("area_id")
    if isinstance(raw_area_id, str):
        stripped_id = raw_area_id.strip()
        if stripped_id and stripped_id.lower() not in INVALID_AREA_STATES:
            if (area := registry.async_get_area(stripped_id)) is not None:
                return (area.id, area.name)

    # Priority 2: area_name or area attribute (case-insensitive against id or name)
    for attr_key in ("area_name", "area"):
        raw_attr = state.attributes.get(attr_key)
        if isinstance(raw_attr, str) and (area := _match_area(registry, raw_attr)) is not None:
            return (area.id, area.name)

    # Priority 3: state string (case-insensitive against id or name)
    if isinstance(state.state, str) and (area := _match_area(registry, state.state)) is not None:
        return (area.id, area.name)

    return (None, None)


def is_state_away(state: State | None, person_state: State | None) -> bool:
    """Return True if person_state or location state indicates the user is away."""
    if person_state is not None:
        person_val = person_state.state.strip().lower()
        if person_val not in ("home", "unknown", "unavailable", ""):
            return True

    if state is not None and state.state.strip().lower() == "away":
        return True

    return False


class RoomResolver:
    """Resolve and debounce single-sensor room transitions and away state."""

    def __init__(
        self,
        hass: HomeAssistant,
        location_sensor: str,
        person_entity: str | None = None,
        dwell_seconds: float = DEFAULT_DWELL_SECONDS,
        on_room_change: Callable[[RoomState], None] | None = None,
    ) -> None:
        """Initialize the room resolver."""
        self.hass = hass
        self._location_sensor = location_sensor
        self._person_entity = person_entity or None
        self._dwell_seconds = dwell_seconds
        self._on_room_change = on_room_change
        self._current_state = RoomState(
            area_id=None,
            area_name=None,
            is_away=False,
            raw_state=None,
            source_entity=location_sensor,
            pending_area_id=None,
        )
        self._unsub_state: CALLBACK_TYPE | None = None
        self._pending_cancel: CALLBACK_TYPE | None = None
        self._pending_target: tuple[str | None, str | None, bool, str | None] | None = None

    @property
    def current_state(self) -> RoomState:
        """Return the latest committed room state."""
        return self._current_state

    async def async_start(self) -> RoomState:
        """Immediately evaluate current state and subscribe to state changes."""
        await self.async_stop()
        area_id, area_name, is_away, raw_state = self._evaluate()
        self._current_state = RoomState(
            area_id=area_id,
            area_name=area_name,
            is_away=is_away,
            raw_state=raw_state,
            source_entity=self._location_sensor,
            pending_area_id=None,
        )
        entities = [self._location_sensor]
        if self._person_entity is not None:
            entities.append(self._person_entity)
        self._unsub_state = async_track_state_change_event(
            self.hass,
            entities,
            self._handle_state_change,
        )
        return self._current_state

    async def async_stop(self) -> None:
        """Cancel any pending dwell timer and unsubscribe from state listeners."""
        self._cancel_pending_timer()
        if self._unsub_state is not None:
            self._unsub_state()
            self._unsub_state = None
        if self._current_state.pending_area_id is not None:
            self._current_state = replace(self._current_state, pending_area_id=None)

    def update_options(self, *, dwell_seconds: float) -> None:
        """Update configurable resolver options."""
        self._dwell_seconds = dwell_seconds

    def _evaluate(self) -> tuple[str | None, str | None, bool, str | None]:
        loc_state = self.hass.states.get(self._location_sensor)
        person_state = (
            self.hass.states.get(self._person_entity) if self._person_entity is not None else None
        )
        raw_state = loc_state.state if loc_state is not None else None
        away = is_state_away(loc_state, person_state)
        if away:
            return (None, None, True, raw_state)
        area_id, area_name = resolve_area_from_state(self.hass, loc_state)
        return (area_id, area_name, False, raw_state)

    def _cancel_pending_timer(self) -> None:
        if self._pending_cancel is not None:
            self._pending_cancel()
            self._pending_cancel = None
        self._pending_target = None

    def _commit(
        self,
        area_id: str | None,
        area_name: str | None,
        is_away: bool,
        raw_state: str | None,
    ) -> None:
        self._cancel_pending_timer()
        new_state = RoomState(
            area_id=area_id,
            area_name=area_name,
            is_away=is_away,
            raw_state=raw_state,
            source_entity=self._location_sensor,
            pending_area_id=None,
        )
        self._current_state = new_state
        if self._on_room_change is not None:
            self._on_room_change(new_state)

    @callback
    def _handle_state_change(self, _event: Event[EventStateChangedData]) -> None:
        area_id, area_name, is_away, raw_state = self._evaluate()

        if is_away and not self._current_state.is_away:
            self._commit(None, None, True, raw_state)
            return

        if (area_id, is_away) == (self._current_state.area_id, self._current_state.is_away):
            self._cancel_pending_timer()
            if (
                self._current_state.pending_area_id is not None
                or self._current_state.raw_state != raw_state
                or self._current_state.area_name != area_name
            ):
                self._current_state = replace(
                    self._current_state,
                    area_name=area_name,
                    raw_state=raw_state,
                    pending_area_id=None,
                )
            return

        if (self._current_state.is_away and not is_away) or self._dwell_seconds <= 0:
            self._commit(area_id, area_name, is_away, raw_state)
            return

        if (
            self._pending_cancel is not None
            and self._pending_target is not None
            and (self._pending_target[0], self._pending_target[2]) == (area_id, is_away)
        ):
            self._pending_target = (area_id, area_name, is_away, raw_state)
            return

        self._cancel_pending_timer()
        self._pending_target = (area_id, area_name, is_away, raw_state)
        self._current_state = replace(self._current_state, pending_area_id=area_id)

        @callback
        def _on_dwell_elapsed(_now: datetime) -> None:
            target = self._pending_target
            self._pending_cancel = None
            self._pending_target = None
            if target is None:
                return
            self._commit(*target)

        self._pending_cancel = async_call_later(
            self.hass,
            self._dwell_seconds,
            _on_dwell_elapsed,
        )
