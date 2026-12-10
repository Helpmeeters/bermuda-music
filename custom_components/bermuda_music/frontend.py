"""Frontend resource registration and WebSocket commands for Helpmeet: Bermuda Music."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Final

import voluptuous as vol

from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, entity_registry as er

from .const import DATA_COORDINATORS, DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_URL: Final = "/bermuda_music/bermuda-music-card.js"
DATA_FRONTEND_REGISTERED: Final = "frontend_registered"
DATA_WS_REGISTERED: Final = "ws_registered"
DEFAULT_CARD_VERSION: Final = "0.2.0"
WS_TYPE_SET_DETAILS_EXPANDED: Final = "bermuda_music/set_details_expanded"
WS_TYPE_SET_PLAYER_MUTED: Final = "bermuda_music/set_player_muted"

_MANIFEST_PATH: Final = Path(__file__).parent / "manifest.json"
_CARD_PATH: Final = Path(__file__).parent / "frontend" / "bermuda-music-card.js"


def _read_manifest_version() -> str:
    """Read integration version from manifest.json with fallback."""
    try:
        data = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return DEFAULT_CARD_VERSION
    if not isinstance(data, dict):
        return DEFAULT_CARD_VERSION
    version = data.get("version")
    return str(version) if version else DEFAULT_CARD_VERSION


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_SET_DETAILS_EXPANDED,
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("expanded"): bool,
    }
)
@websocket_api.async_response
async def ws_set_details_expanded(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Persist expanded/collapsed state for a Bermuda Music card."""
    entity_id: str = msg["entity_id"]
    expanded: bool = bool(msg["expanded"])

    ent_entry = er.async_get(hass).async_get(entity_id)
    if ent_entry is None or ent_entry.config_entry_id is None:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_FOUND,
            f"Entity {entity_id} not found",
        )
        return

    coordinators: dict[str, Any] = hass.data.get(DOMAIN, {}).get(DATA_COORDINATORS, {})
    coordinator = coordinators.get(ent_entry.config_entry_id)
    if coordinator is None:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_FOUND,
            f"Coordinator for {entity_id} not found",
        )
        return

    await coordinator.async_set_details_expanded(expanded)
    connection.send_result(msg["id"], {"entity_id": entity_id, "expanded": expanded})


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_TYPE_SET_PLAYER_MUTED,
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("player_entity_id"): cv.entity_id,
        vol.Required("muted"): bool,
    }
)
@websocket_api.async_response
async def ws_set_player_muted(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Mute or unmute a managed speaker for a Bermuda Music entity."""
    entity_id: str = msg["entity_id"]
    player_entity_id: str = msg["player_entity_id"]
    muted: bool = bool(msg["muted"])

    ent_entry = er.async_get(hass).async_get(entity_id)
    if ent_entry is None or ent_entry.config_entry_id is None:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_FOUND,
            f"Entity {entity_id} not found",
        )
        return

    coordinators: dict[str, Any] = hass.data.get(DOMAIN, {}).get(DATA_COORDINATORS, {})
    coordinator = coordinators.get(ent_entry.config_entry_id)
    if coordinator is None:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_FOUND,
            f"Coordinator for {entity_id} not found",
        )
        return

    if player_entity_id not in coordinator.volume_controller.all_managed_players:
        connection.send_error(
            msg["id"],
            "invalid_player",
            f"Player {player_entity_id} is not managed by {entity_id}",
        )
        return

    await coordinator.async_set_player_muted(player_entity_id, muted)
    connection.send_result(
        msg["id"],
        {
            "entity_id": entity_id,
            "player_entity_id": player_entity_id,
            "muted": muted,
        },
    )


async def async_register_frontend(hass: HomeAssistant) -> None:
    """Register the Bermuda Music Lovelace card static path, JS module, and WS commands."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get(DATA_WS_REGISTERED):
        websocket_api.async_register_command(hass, ws_set_details_expanded)
        websocket_api.async_register_command(hass, ws_set_player_muted)
        domain_data[DATA_WS_REGISTERED] = True

    if domain_data.get(DATA_FRONTEND_REGISTERED):
        return

    version = await hass.async_add_executor_job(_read_manifest_version)

    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    CARD_URL,
                    str(_CARD_PATH),
                    cache_headers=False,
                )
            ]
        )

    try:
        frontend.add_extra_js_url(hass, f"{CARD_URL}?v={version}")
    except KeyError:
        _LOGGER.debug("Frontend component not loaded; skipping add_extra_js_url")

    domain_data[DATA_FRONTEND_REGISTERED] = True
