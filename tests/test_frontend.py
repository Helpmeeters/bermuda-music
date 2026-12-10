"""Tests for the bundled Bermuda Music frontend card and registration."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.bermuda_music.const import DOMAIN
from custom_components.bermuda_music.frontend import (
    CARD_URL,
    DATA_FRONTEND_REGISTERED,
    DEFAULT_CARD_VERSION,
    async_register_frontend,
)
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

CARD_JS_PATH = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "bermuda_music"
    / "frontend"
    / "bermuda-music-card.js"
)
MANIFEST_PATH = (
    Path(__file__).resolve().parent.parent / "custom_components" / "bermuda_music" / "manifest.json"
)


def test_card_js_exists_and_contains_required_markers() -> None:
    """Bundled card JS exists, is non-empty, and includes required Lovelace APIs."""
    assert CARD_JS_PATH.is_file()
    content = CARD_JS_PATH.read_text(encoding="utf-8")
    assert len(content) > 0
    for marker in (
        "bermuda-music-card",
        "customCards",
        "getConfigForm",
        "media-control",
        "room_allocations",
    ):
        assert marker in content


def test_card_js_valid_syntax() -> None:
    """Bundled card JS passes `node --check` syntax validation."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node binary not available")
    result = subprocess.run(
        [node, "--check", str(CARD_JS_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


async def test_async_register_frontend_is_idempotent_and_serves_card(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
) -> None:
    """async_register_frontend serves static JS, adds extra JS URL once, and is idempotent."""
    assert await async_setup_component(hass, "http", {})
    manifest_version = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["version"]
    expected_url = f"{CARD_URL}?v={manifest_version}"

    with patch("homeassistant.components.frontend.add_extra_js_url") as mock_add_extra_js_url:
        await async_register_frontend(hass)
        await async_register_frontend(hass)

    mock_add_extra_js_url.assert_called_once_with(hass, expected_url)
    assert hass.data[DOMAIN][DATA_FRONTEND_REGISTERED] is True

    client = await hass_client()
    response = await client.get(CARD_URL)
    assert response.status == 200
    body = await response.text()
    assert "bermuda-music-card" in body


async def test_async_register_frontend_fallback_version_without_http(
    hass: HomeAssistant,
) -> None:
    """Missing manifest falls back to DEFAULT_CARD_VERSION and handles hass.http=None."""
    assert hass.http is None
    with (
        patch(
            "custom_components.bermuda_music.frontend._MANIFEST_PATH",
            Path("/nonexistent/manifest.json"),
        ),
        patch("homeassistant.components.frontend.add_extra_js_url") as mock_add_extra_js_url,
    ):
        await async_register_frontend(hass)
        await async_register_frontend(hass)

    mock_add_extra_js_url.assert_called_once_with(hass, f"{CARD_URL}?v={DEFAULT_CARD_VERSION}")
