"""Helpmeet: Bermuda Music integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant

from .const import (
    DATA_COORDINATORS,
    DATA_OWNERSHIP,
    DATA_SHUTDOWN_REGISTERED,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import BermudaMusicCoordinator
from .frontend import async_register_frontend
from .volume_controller import SpeakerOwnershipRegistry


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Helpmeet: Bermuda Music from a config entry."""
    domain_data = hass.data.setdefault(
        DOMAIN,
        {
            DATA_OWNERSHIP: SpeakerOwnershipRegistry(),
            DATA_COORDINATORS: {},
            DATA_SHUTDOWN_REGISTERED: False,
        },
    )
    await async_register_frontend(hass)
    ownership: SpeakerOwnershipRegistry = domain_data.setdefault(
        DATA_OWNERSHIP, SpeakerOwnershipRegistry()
    )
    coordinators: dict[str, BermudaMusicCoordinator] = domain_data.setdefault(DATA_COORDINATORS, {})

    if not domain_data.get(DATA_SHUTDOWN_REGISTERED):
        domain_data[DATA_SHUTDOWN_REGISTERED] = True

        async def _async_on_hass_stop(_event: Event) -> None:
            for coord in list(coordinators.values()):
                if coord.volume_controller.is_active:
                    await coord.async_end_session(stop_leader=False)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_on_hass_stop)

    coordinator = BermudaMusicCoordinator(hass, entry, ownership)
    await coordinator.async_start()
    coordinators[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Helpmeet: Bermuda Music config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        domain_data = hass.data.get(DOMAIN, {})
        coordinators: dict[str, BermudaMusicCoordinator] = domain_data.get(DATA_COORDINATORS, {})
        coordinator = coordinators.pop(entry.entry_id, None)
        if coordinator is not None:
            await coordinator.async_stop()
    return unload_ok
