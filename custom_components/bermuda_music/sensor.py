"""Diagnostic room sensor for Helpmeet: Bermuda Music."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_ACTIVE_PLAYERS,
    ATTR_AWAY,
    ATTR_CURRENT_AREA_ID,
    ATTR_CURRENT_AREA_NAME,
    ATTR_CURRENT_FLOOR_ID,
    ATTR_CURRENT_FLOOR_NAME,
    ATTR_GROUPED_PLAYERS,
    ATTR_LEADER_PLAYER,
    ATTR_ROOM_ALLOCATIONS,
    CONF_NAME,
    DATA_COORDINATORS,
    DEFAULT_NAME,
    DOMAIN,
)
from .coordinator import BermudaMusicCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Bermuda Music diagnostic room sensor."""
    coordinator: BermudaMusicCoordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]
    async_add_entities([BermudaMusicRoomSensor(coordinator, entry)])


class BermudaMusicRoomSensor(SensorEntity):
    """Diagnostic sensor exposing the resolved room and active speaker state."""

    _attr_has_entity_name = True
    _attr_translation_key = "current_room"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False

    def __init__(self, coordinator: BermudaMusicCoordinator, entry: ConfigEntry) -> None:
        """Initialize the diagnostic room sensor."""
        self._coordinator = coordinator
        self._entry = entry
        entry_name = str(
            entry.options.get(CONF_NAME) or entry.data.get(CONF_NAME) or entry.title or DEFAULT_NAME
        )
        self._attr_unique_id = f"{entry.entry_id}_current_room"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry_name,
            manufacturer="Helpmeet",
            model="Bermuda Music",
        )

    async def async_added_to_hass(self) -> None:
        """Register coordinator listener."""
        await super().async_added_to_hass()
        self.async_on_remove(self._coordinator.add_listener(self._handle_coordinator_update))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write updated sensor state when coordinator notifies."""
        self.async_write_ha_state()

    @property
    def native_value(self) -> str | None:
        """Return 'Away' when away, else resolved area name or None."""
        room_state = self._coordinator.room_state
        if room_state.is_away:
            return "Away"
        return room_state.area_name

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return room resolution and active session diagnostic attributes."""
        room_state = self._coordinator.room_state
        vc = self._coordinator.volume_controller
        floor_id, floor_name = vc.resolve_area_floor(room_state.area_id)
        alloc_area_id = vc.current_area_id if vc.is_active else room_state.area_id
        return {
            ATTR_CURRENT_AREA_ID: room_state.area_id,
            ATTR_CURRENT_AREA_NAME: room_state.area_name,
            ATTR_CURRENT_FLOOR_ID: floor_id,
            ATTR_CURRENT_FLOOR_NAME: floor_name,
            ATTR_ACTIVE_PLAYERS: vc.active_players,
            ATTR_LEADER_PLAYER: vc.leader_player,
            ATTR_GROUPED_PLAYERS: vc.grouped_players,
            ATTR_AWAY: room_state.is_away,
            ATTR_ROOM_ALLOCATIONS: vc.compute_room_allocations(
                alloc_area_id,
                is_away=room_state.is_away,
            ),
            "source_entity": room_state.source_entity,
            "pending_area_id": room_state.pending_area_id,
        }
