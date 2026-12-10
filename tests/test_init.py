"""Tests for integration setup, unload, shutdown hook, repairs, and diagnostics."""

from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bermuda_music.const import (
    CONF_DWELL_SECONDS,
    CONF_LOCATION_SENSOR,
    CONF_MEDIA_PLAYERS,
    CONF_NAME,
    CONF_VOLUME_RAMP_MS,
    DATA_COORDINATORS,
    DOMAIN,
    REPAIR_PLAYER_MISSING,
    REPAIR_PLAYER_NO_AREA,
)
from custom_components.bermuda_music.diagnostics import async_get_config_entry_diagnostics
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .conftest import create_area, setup_recording_speakers


def _calls_for(calls: list, entity_id: str) -> list:
    """Filter service calls targeting entity_id."""
    return [call for call in calls if call.data.get("entity_id") == entity_id]


async def test_setup_unload_and_shutdown_restores_volumes(
    hass: HomeAssistant,
) -> None:
    """Setup creates entities, shutdown hook restores volumes, and unload cleans up."""
    area_office = create_area(hass, "Man Cave")
    area_kitchen = create_area(hass, "Kitchen")
    calls, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.33,
            },
            {
                "key": "kitchen",
                "object_id": "yummydoot",
                "area_id": area_kitchen.id,
                "volume_level": 0.66,
            },
        ],
    )
    p_office = players["office"]
    p_kitchen = players["kitchen"]
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p_office, p_kitchen],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={CONF_DWELL_SECONDS: 0, CONF_VOLUME_RAMP_MS: 0},
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.entry_id in hass.data[DOMAIN][DATA_COORDINATORS]
    ent_reg = er.async_get(hass)
    mp_entity_id = ent_reg.async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    assert mp_entity_id is not None

    # Start playback session -> kitchen silenced to 0.0
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )
    assert _calls_for(calls.volume_set, p_kitchen)[-1].data["volume_level"] == 0.0

    # Firing EVENT_HOMEASSISTANT_STOP restores snapshotted volumes without calling media_stop
    calls.volume_set.clear()
    calls.media_stop.clear()
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    assert calls.media_stop == []
    assert _calls_for(calls.volume_set, p_office)[-1].data["volume_level"] == 0.33
    assert _calls_for(calls.volume_set, p_kitchen)[-1].data["volume_level"] == 0.66
    assert hass.data[DOMAIN][DATA_COORDINATORS][entry.entry_id].volume_controller.is_active is False

    # Start another session and test unload restores volumes too
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )
    calls.volume_set.clear()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.entry_id not in hass.data[DOMAIN][DATA_COORDINATORS]
    assert _calls_for(calls.volume_set, p_office)[-1].data["volume_level"] == 0.33
    assert _calls_for(calls.volume_set, p_kitchen)[-1].data["volume_level"] == 0.66


async def test_repair_issues_created_and_cleared(
    hass: HomeAssistant,
) -> None:
    """Repair issues are created for missing or un-area'd players and cleared when fixed."""
    area_office = create_area(hass, "Man Cave")
    _, players = await setup_recording_speakers(
        hass,
        [
            {"key": "good", "object_id": "manlydoot", "area_id": area_office.id},
            {"key": "no_area", "object_id": "orphan"},
        ],
    )
    p_good = players["good"]
    p_no_area = players["no_area"]
    p_missing = "media_player.deleted_speaker"
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Repair Test",
        data={
            CONF_NAME: "Repair Test",
            CONF_MEDIA_PLAYERS: [p_good, p_no_area, p_missing],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    issue_reg = ir.async_get(hass)
    no_area_issue_id = f"{REPAIR_PLAYER_NO_AREA}_{entry.entry_id}_{p_no_area}"
    missing_issue_id = f"{REPAIR_PLAYER_MISSING}_{entry.entry_id}_{p_missing}"
    good_no_area_id = f"{REPAIR_PLAYER_NO_AREA}_{entry.entry_id}_{p_good}"

    assert issue_reg.async_get_issue(DOMAIN, no_area_issue_id) is not None
    assert issue_reg.async_get_issue(DOMAIN, missing_issue_id) is not None
    assert issue_reg.async_get_issue(DOMAIN, good_no_area_id) is None

    # Assigning an Area to p_no_area clears its repair issue automatically
    ent_reg = er.async_get(hass)
    ent_reg.async_update_entity(p_no_area, area_id=area_office.id)
    await hass.async_block_till_done()
    assert issue_reg.async_get_issue(DOMAIN, no_area_issue_id) is None

    # Removing p_good from registry and state creates a player_missing repair issue
    ent_reg.async_remove(p_good)
    hass.states.async_remove(p_good)
    await hass.async_block_till_done()
    assert issue_reg.async_get_issue(DOMAIN, f"{REPAIR_PLAYER_MISSING}_{entry.entry_id}_{p_good}")


async def test_diagnostics_payload(
    hass: HomeAssistant,
) -> None:
    """Diagnostics returns entry config, room state, session state, and player-area map."""
    area_office = create_area(hass, "Man Cave")
    area_kitchen = create_area(hass, "Kitchen")
    _, players = await setup_recording_speakers(
        hass,
        [
            {
                "key": "office",
                "object_id": "manlydoot",
                "area_id": area_office.id,
                "volume_level": 0.35,
            },
            {
                "key": "kitchen",
                "object_id": "yummydoot",
                "area_id": area_kitchen.id,
                "volume_level": 0.45,
            },
        ],
    )
    p_office = players["office"]
    p_kitchen = players["kitchen"]
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Diag Music",
        data={
            CONF_NAME: "Diag Music",
            CONF_MEDIA_PLAYERS: [p_office, p_kitchen],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={CONF_DWELL_SECONDS: 0, CONF_VOLUME_RAMP_MS: 0},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mp_entity_id = er.async_get(hass).async_get_entity_id(
        "media_player", DOMAIN, f"{entry.entry_id}_media_player"
    )
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN, "turn_on", {"entity_id": mp_entity_id}, blocking=True
    )

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["entry_id"] == entry.entry_id
    assert diag["room_state"]["area_id"] == area_office.id
    assert diag["room_state"]["area_name"] == "Man Cave"
    assert diag["room_state"]["is_away"] is False
    assert diag["session"]["is_active"] is True
    assert diag["session"]["leader_player"] == p_office
    assert diag["session"]["active_players"] == [p_office]
    assert diag["session"]["grouped_players"] == [p_office, p_kitchen]
    assert diag["session"]["current_volume"] == 0.35
    assert "remembered_volumes" in diag["session"]
    assert diag["player_to_area"] == {
        p_office: area_office.id,
        p_kitchen: area_kitchen.id,
    }
    assert diag["floor_media_players"] == {}
    assert diag["area_backup_players"] == {}
    assert len(diag["room_allocations"]) == 2
