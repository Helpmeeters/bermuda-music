"""Diagnostics support for Helpmeet: Bermuda Music."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DATA_COORDINATORS, DOMAIN
from .coordinator import BermudaMusicCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a Bermuda Music config entry."""
    coordinator: BermudaMusicCoordinator = hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id]
    room_state = coordinator.room_state
    vc = coordinator.volume_controller
    alloc_area_id = vc.current_area_id if vc.is_active else room_state.area_id

    return {
        "entry": {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "room_state": {
            "area_id": room_state.area_id,
            "area_name": room_state.area_name,
            "is_away": room_state.is_away,
            "raw_state": room_state.raw_state,
            "source_entity": room_state.source_entity,
            "pending_area_id": room_state.pending_area_id,
        },
        "session": {
            "is_active": vc.is_active,
            "leader_player": vc.leader_player,
            "active_players": vc.active_players,
            "grouped_players": vc.grouped_players,
            "current_area_id": vc.current_area_id,
            "current_volume": vc.current_volume,
            "remembered_volumes": vc.remembered_volumes,
        },
        "player_to_area": {
            entity_id: vc.resolve_player_area(entity_id) for entity_id in vc.all_managed_players
        },
        "floor_media_players": coordinator.floor_media_players,
        "area_backup_players": coordinator.area_backup_players,
        "room_allocations": vc.compute_room_allocations(
            alloc_area_id,
            is_away=room_state.is_away,
        ),
    }
