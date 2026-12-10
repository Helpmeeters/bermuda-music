"""Frontend resource registration for Helpmeet: Bermuda Music."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Final

from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_URL: Final = "/bermuda_music/bermuda-music-card.js"
DATA_FRONTEND_REGISTERED: Final = "frontend_registered"
DEFAULT_CARD_VERSION: Final = "0.2.0"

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


async def async_register_frontend(hass: HomeAssistant) -> None:
    """Register the Bermuda Music Lovelace card static path and JS module."""
    domain_data = hass.data.setdefault(DOMAIN, {})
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
