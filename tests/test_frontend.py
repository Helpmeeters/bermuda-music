"""Tests for the bundled Bermuda Music frontend card and registration."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import (
    ClientSessionGenerator,
    WebSocketGenerator,
)

from custom_components.bermuda_music.const import (
    ATTR_DETAILS_EXPANDED,
    ATTR_MUTED_PLAYERS,
    ATTR_ROOM_ALLOCATIONS,
    CONF_FLOOR_MEDIA_PLAYERS,
    CONF_LOCATION_SENSOR,
    CONF_MEDIA_PLAYERS,
    CONF_NAME,
    DATA_UI_STORE,
    DOMAIN,
)
from custom_components.bermuda_music.frontend import (
    CARD_URL,
    DATA_FRONTEND_REGISTERED,
    DATA_WS_REGISTERED,
    DEFAULT_CARD_VERSION,
    WS_TYPE_SET_DETAILS_EXPANDED,
    WS_TYPE_SET_PLAYER_MUTED,
    async_register_frontend,
)
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from .conftest import create_area, create_floor, setup_recording_speakers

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
        "details_expanded",
        "bermuda_music/set_details_expanded",
        "bermuda_music/set_player_muted",
        "mute-btn",
        "mute-btn--muted",
        "muted-badge",
        "stopPropagation",
        "aria-pressed",
        "summary-bar",
        "[hidden]",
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
    assert hass.data[DOMAIN][DATA_WS_REGISTERED] is True


async def test_ws_set_details_expanded_updates_attribute_and_persists(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """WS command updates details_expanded attribute, persists in Store, and handles errors."""
    area_office = create_area(hass, "Man Cave")
    _, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.30,
            },
        ],
    )
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [players["office"]],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    initial_state = hass.states.get(mp_entity_id)
    assert initial_state is not None
    assert initial_state.attributes[ATTR_DETAILS_EXPANDED] is True

    ws_client = await hass_ws_client(hass)

    # Collapse via WS
    await ws_client.send_json(
        {
            "id": 1,
            "type": WS_TYPE_SET_DETAILS_EXPANDED,
            "entity_id": mp_entity_id,
            "expanded": False,
        }
    )
    resp = await ws_client.receive_json()
    assert resp["success"] is True
    assert resp["result"] == {"entity_id": mp_entity_id, "expanded": False}
    await hass.async_block_till_done()

    collapsed_state = hass.states.get(mp_entity_id)
    assert collapsed_state is not None
    assert collapsed_state.attributes[ATTR_DETAILS_EXPANDED] is False

    # Unknown entity returns not_found
    await ws_client.send_json(
        {
            "id": 2,
            "type": WS_TYPE_SET_DETAILS_EXPANDED,
            "entity_id": "media_player.nonexistent_bermuda",
            "expanded": True,
        }
    )
    err_resp = await ws_client.receive_json()
    assert err_resp["success"] is False
    assert err_resp["error"]["code"] == "not_found"

    # Unload, drop in-memory UI store cache to simulate HA restart, and reload from Store
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.data[DOMAIN].pop(DATA_UI_STORE, None)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    reloaded_state = hass.states.get(mp_entity_id)
    assert reloaded_state is not None
    assert reloaded_state.attributes[ATTR_DETAILS_EXPANDED] is False

    # Expand back to True via WS
    await ws_client.send_json(
        {
            "id": 3,
            "type": WS_TYPE_SET_DETAILS_EXPANDED,
            "entity_id": mp_entity_id,
            "expanded": True,
        }
    )
    resp2 = await ws_client.receive_json()
    assert resp2["success"] is True
    assert resp2["result"] == {"entity_id": mp_entity_id, "expanded": True}
    await hass.async_block_till_done()

    expanded_state = hass.states.get(mp_entity_id)
    assert expanded_state is not None
    assert expanded_state.attributes[ATTR_DETAILS_EXPANDED] is True


async def test_ws_set_player_muted_updates_state_persists_and_validates(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """bermuda_music/set_player_muted updates area & floor players, persists, and validates."""
    floor_main = create_floor(hass, "Main Floor", level=1)
    area_office = create_area(hass, "Man Cave", floor_id=floor_main.floor_id)
    calls, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.40,
            },
            {
                "key": "floor_sub",
                "object_id": "main_floor_audio",
                "volume_level": 0.25,
            },
        ],
    )
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [players["office"]],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={
            CONF_FLOOR_MEDIA_PLAYERS: {floor_main.floor_id: [players["floor_sub"]]},
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    ws_client = await hass_ws_client(hass)

    # Start playback session so both office and floor_sub are active
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )
    await hass.async_block_till_done()

    # Mute floor player via WS while playing
    await ws_client.send_json(
        {
            "id": 1,
            "type": WS_TYPE_SET_PLAYER_MUTED,
            "entity_id": mp_entity_id,
            "player_entity_id": players["floor_sub"],
            "muted": True,
        }
    )
    resp = await ws_client.receive_json()
    assert resp["success"] is True
    assert resp["result"] == {
        "entity_id": mp_entity_id,
        "player_entity_id": players["floor_sub"],
        "muted": True,
    }
    await hass.async_block_till_done()

    state = hass.states.get(mp_entity_id)
    assert state is not None
    assert state.attributes[ATTR_MUTED_PLAYERS] == [players["floor_sub"]]
    alloc = {a["entity_id"]: a for a in state.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert alloc[players["floor_sub"]]["muted"] is True
    assert alloc[players["floor_sub"]]["will_play"] is False
    assert alloc[players["floor_sub"]]["is_active"] is False
    assert alloc[players["floor_sub"]]["target_volume"] == 0.0
    assert alloc[players["office"]]["is_active"] is True
    assert [c for c in calls.volume_set if c.data["entity_id"] == players["floor_sub"]][-1].data[
        "volume_level"
    ] == 0.0

    # Invalid / unmanaged player returns invalid_player
    await ws_client.send_json(
        {
            "id": 2,
            "type": WS_TYPE_SET_PLAYER_MUTED,
            "entity_id": mp_entity_id,
            "player_entity_id": "media_player.unknown_speaker",
            "muted": True,
        }
    )
    err_resp = await ws_client.receive_json()
    assert err_resp["success"] is False
    assert err_resp["error"]["code"] == "invalid_player"

    # Unknown entity_id returns not_found
    await ws_client.send_json(
        {
            "id": 3,
            "type": WS_TYPE_SET_PLAYER_MUTED,
            "entity_id": "media_player.nonexistent_bermuda",
            "player_entity_id": players["floor_sub"],
            "muted": True,
        }
    )
    err_resp2 = await ws_client.receive_json()
    assert err_resp2["success"] is False
    assert err_resp2["error"]["code"] == "not_found"

    # Simulate HA restart: muted floor_sub persists
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.data[DOMAIN].pop(DATA_UI_STORE, None)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    reloaded = hass.states.get(mp_entity_id)
    assert reloaded is not None
    assert reloaded.attributes[ATTR_MUTED_PLAYERS] == [players["floor_sub"]]
    reloaded_alloc = {a["entity_id"]: a for a in reloaded.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert reloaded_alloc[players["floor_sub"]]["muted"] is True

    # Unmute floor_sub via WS
    await ws_client.send_json(
        {
            "id": 4,
            "type": WS_TYPE_SET_PLAYER_MUTED,
            "entity_id": mp_entity_id,
            "player_entity_id": players["floor_sub"],
            "muted": False,
        }
    )
    resp2 = await ws_client.receive_json()
    assert resp2["success"] is True
    assert resp2["result"]["muted"] is False
    await hass.async_block_till_done()

    unmuted = hass.states.get(mp_entity_id)
    assert unmuted is not None
    assert unmuted.attributes[ATTR_MUTED_PLAYERS] == []
    unmuted_alloc = {a["entity_id"]: a for a in unmuted.attributes[ATTR_ROOM_ALLOCATIONS]}
    assert unmuted_alloc[players["floor_sub"]]["muted"] is False
    assert unmuted_alloc[players["floor_sub"]]["will_play"] is True
