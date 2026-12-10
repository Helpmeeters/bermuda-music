"""Tests for the Helpmeet: Bermuda Music config and options flows."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bermuda_music.config_flow import (
    OPTIONS_MENU_OPTIONS,
    async_get_bermuda_proxy_area_ids,
)
from custom_components.bermuda_music.const import (
    AWAY_PAUSE_AFTER_TIMEOUT,
    AWAY_PAUSE_IMMEDIATELY,
    BERMUDA_DOMAIN,
    CONF_AREA_BACKUP_PLAYERS,
    CONF_AWAY_BEHAVIOR,
    CONF_AWAY_TIMEOUT_SECONDS,
    CONF_DWELL_SECONDS,
    CONF_FLOOR_MEDIA_PLAYERS,
    CONF_LOCATION_SENSOR,
    CONF_MEDIA_PLAYERS,
    CONF_NAME,
    CONF_PERSON_ENTITY,
    CONF_RESTORE_VOLUMES_ON_STOP,
    CONF_UNMAPPED_ROOM_BEHAVIOR,
    CONF_VOLUME_RAMP_MS,
    DEFAULT_AWAY_BEHAVIOR,
    DEFAULT_AWAY_TIMEOUT_SECONDS,
    DEFAULT_DWELL_SECONDS,
    DEFAULT_NAME,
    DEFAULT_RESTORE_VOLUMES_ON_STOP,
    DEFAULT_UNMAPPED_ROOM_BEHAVIOR,
    DEFAULT_VOLUME_RAMP_MS,
    DOMAIN,
    UNMAPPED_KEEP_LAST,
    UNMAPPED_SILENCE_ALL,
)
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr

from .conftest import GROUPABLE_FEATURES, create_area, create_floor, setup_mock_media_player

NON_GROUPABLE_FEATURES = int(GROUPABLE_FEATURES & ~MediaPlayerEntityFeature.GROUPING)


@pytest.fixture
def mock_setup_entry():
    """Patch async_setup_entry while __init__.py is a placeholder."""
    with patch(
        "custom_components.bermuda_music.async_setup_entry",
        create=True,
        return_value=True,
    ) as mock_setup:
        yield mock_setup


async def test_abort_when_bermuda_not_installed(hass: HomeAssistant) -> None:
    """Flow aborts when Bermuda is neither loaded nor configured."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "bermuda_not_installed"


async def test_succeeds_when_bermuda_in_components(
    hass: HomeAssistant,
    mock_setup_entry,
) -> None:
    """Flow proceeds when 'bermuda' is in hass.config.components without a config entry."""
    hass.config.components.add(BERMUDA_DOMAIN)
    area = create_area(hass, "Man Cave")
    player = setup_mock_media_player(hass, "manlydoot", area_id=area.id)
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: DEFAULT_NAME,
            CONF_MEDIA_PLAYERS: [player],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert result2["title"] == DEFAULT_NAME
    assert result2["data"] == {
        CONF_NAME: DEFAULT_NAME,
        CONF_MEDIA_PLAYERS: [player],
        CONF_LOCATION_SENSOR: "sensor.drew_current_area",
    }
    mock_setup_entry.assert_called_once()


async def test_succeeds_when_bermuda_config_entry_exists(
    hass: HomeAssistant,
    mock_setup_entry,
) -> None:
    """Flow proceeds when a Bermuda config entry exists even if not yet in components."""
    entry = MockConfigEntry(domain=BERMUDA_DOMAIN, title="Bermuda")
    entry.add_to_hass(hass)

    area = create_area(hass, "Office")
    player = setup_mock_media_player(hass, "house_audio", area_id=area.id)
    hass.states.async_set("sensor.room", "Office")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Office Music",
            CONF_MEDIA_PLAYERS: [player],
            CONF_LOCATION_SENSOR: "sensor.room",
        },
    )
    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert result2["title"] == "Office Music"


async def test_happy_path_with_entity_and_device_areas_and_person(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Happy path creates entry with 2+ players (entity area + device area) and person."""
    man_cave = create_area(hass, "Man Cave")
    bedroom = create_area(hass, "Master Bedroom")

    p1 = setup_mock_media_player(hass, "manlydoot", area_id=man_cave.id)
    p2 = setup_mock_media_player(hass, "sleepydoot", device_area_id=bedroom.id)
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("person.drew", "home")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Drew's Bermuda Music",
            CONF_MEDIA_PLAYERS: [p1, p2],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_PERSON_ENTITY: "person.drew",
        },
    )
    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert result2["title"] == "Drew's Bermuda Music"
    assert result2["data"] == {
        CONF_NAME: "Drew's Bermuda Music",
        CONF_MEDIA_PLAYERS: [p1, p2],
        CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        CONF_PERSON_ENTITY: "person.drew",
    }
    mock_setup_entry.assert_called_once()


async def test_error_player_missing_area(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Selecting a player with no area on entity or device shows player_missing_area."""
    man_cave = create_area(hass, "Man Cave")
    p_with_area = setup_mock_media_player(hass, "manlydoot", area_id=man_cave.id)
    p_no_area = setup_mock_media_player(hass, "orphan_speaker")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: DEFAULT_NAME,
            CONF_MEDIA_PLAYERS: [p_with_area, p_no_area],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    assert result2["type"] is FlowResultType.FORM
    assert result2["errors"] == {CONF_MEDIA_PLAYERS: "player_missing_area"}
    mock_setup_entry.assert_not_called()

    # Fixing selection succeeds
    result3 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: DEFAULT_NAME,
            CONF_MEDIA_PLAYERS: [p_with_area],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    assert result3["type"] is FlowResultType.CREATE_ENTRY


async def test_error_no_players_selected(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Submitting empty media_players list shows no_players_selected."""
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: DEFAULT_NAME,
            CONF_MEDIA_PLAYERS: [],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    assert result2["type"] is FlowResultType.FORM
    assert result2["errors"] == {CONF_MEDIA_PLAYERS: "no_players_selected"}
    mock_setup_entry.assert_not_called()


async def test_error_invalid_location_sensor(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
) -> None:
    """Empty location_sensor triggers invalid_sensor error in validation."""
    from custom_components.bermuda_music.config_flow import BermudaMusicConfigFlow

    area = create_area(hass, "Kitchen")
    player = setup_mock_media_player(hass, "yummydoot", area_id=area.id)

    flow = BermudaMusicConfigFlow()
    flow.hass = hass
    result = await flow.async_step_user(
        {
            CONF_NAME: DEFAULT_NAME,
            CONF_MEDIA_PLAYERS: [player],
            CONF_LOCATION_SENSOR: "   ",
        }
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LOCATION_SENSOR: "invalid_sensor"}


async def test_non_groupable_player_logs_warning_and_succeeds(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A player lacking GROUPING logs a warning without blocking entry creation."""
    area = create_area(hass, "Den")
    player = setup_mock_media_player(
        hass,
        "legacy_speaker",
        area_id=area.id,
        supported_features=NON_GROUPABLE_FEATURES,
    )
    hass.states.async_set("sensor.drew_current_area", "Den")

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with caplog.at_level(logging.WARNING):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: DEFAULT_NAME,
                CONF_MEDIA_PLAYERS: [player],
                CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            },
        )

    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert any(
        "GROUPING" in record.message and player in record.message for record in caplog.records
    )


async def test_multiple_entries_allowed(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Multiple config entries with distinct names are permitted."""
    man_cave = create_area(hass, "Man Cave")
    bedroom = create_area(hass, "Master Bedroom")
    p1 = setup_mock_media_player(hass, "manlydoot", area_id=man_cave.id)
    p2 = setup_mock_media_player(hass, "sleepydoot", area_id=bedroom.id)
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("sensor.partner_current_area", "Master Bedroom")

    first = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    first_done = await hass.config_entries.flow.async_configure(
        first["flow_id"],
        {
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p1],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    assert first_done["type"] is FlowResultType.CREATE_ENTRY

    second = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    second_done = await hass.config_entries.flow.async_configure(
        second["flow_id"],
        {
            CONF_NAME: "Partner Music",
            CONF_MEDIA_PLAYERS: [p2],
            CONF_LOCATION_SENSOR: "sensor.partner_current_area",
        },
    )
    assert second_done["type"] is FlowResultType.CREATE_ENTRY
    assert second_done["title"] == "Partner Music"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


async def test_options_flow_defaults_save_and_validation(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Options flow loads defaults, validates player areas, and saves updated values."""
    man_cave = create_area(hass, "Man Cave")
    kitchen = create_area(hass, "Kitchen")
    p1 = setup_mock_media_player(hass, "manlydoot", area_id=man_cave.id)
    p2 = setup_mock_media_player(hass, "yummydoot", device_area_id=kitchen.id)
    p_no_area = setup_mock_media_player(hass, "no_area_player")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("sensor.drew_fusion_area", "Kitchen")
    hass.states.async_set("person.drew", "home")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p1],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_PERSON_ENTITY: "person.drew",
        },
    )
    entry.add_to_hass(hass)

    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["type"] is FlowResultType.MENU
    assert menu["step_id"] == "init"
    assert menu["menu_options"] == OPTIONS_MENU_OPTIONS
    assert menu["menu_options"] == {
        "general": "General & Room Tracking",
        "floor_players": "Floor Media Players",
        "area_backups": "Non-audio room targets",
    }

    result = await hass.config_entries.options.async_configure(
        menu["flow_id"],
        {"next_step_id": "general"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "general"

    # Verify schema defaults match effective data + defaults
    schema_defaults = {
        key.schema: key.default() if callable(key.default) else key.description
        for key in result["data_schema"].schema
    }
    assert schema_defaults[CONF_MEDIA_PLAYERS] == [p1]
    assert schema_defaults[CONF_LOCATION_SENSOR] == "sensor.drew_current_area"
    assert schema_defaults[CONF_PERSON_ENTITY] == {"suggested_value": "person.drew"}
    assert schema_defaults[CONF_DWELL_SECONDS] == DEFAULT_DWELL_SECONDS
    assert schema_defaults[CONF_UNMAPPED_ROOM_BEHAVIOR] == DEFAULT_UNMAPPED_ROOM_BEHAVIOR
    assert schema_defaults[CONF_AWAY_BEHAVIOR] == DEFAULT_AWAY_BEHAVIOR
    assert schema_defaults[CONF_AWAY_TIMEOUT_SECONDS] == DEFAULT_AWAY_TIMEOUT_SECONDS
    assert schema_defaults[CONF_VOLUME_RAMP_MS] == DEFAULT_VOLUME_RAMP_MS
    assert schema_defaults[CONF_RESTORE_VOLUMES_ON_STOP] == DEFAULT_RESTORE_VOLUMES_ON_STOP

    # Validation failure for player missing area
    result_err = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_MEDIA_PLAYERS: [p1, p_no_area],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_DWELL_SECONDS: 5.0,
            CONF_UNMAPPED_ROOM_BEHAVIOR: UNMAPPED_KEEP_LAST,
            CONF_AWAY_BEHAVIOR: AWAY_PAUSE_AFTER_TIMEOUT,
            CONF_AWAY_TIMEOUT_SECONDS: 120.0,
            CONF_VOLUME_RAMP_MS: 250.0,
            CONF_RESTORE_VOLUMES_ON_STOP: True,
        },
    )
    assert result_err["type"] is FlowResultType.FORM
    assert result_err["errors"] == {CONF_MEDIA_PLAYERS: "player_missing_area"}

    # Validation failure for empty media_players
    result_empty = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_MEDIA_PLAYERS: [],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_DWELL_SECONDS: 5.0,
            CONF_UNMAPPED_ROOM_BEHAVIOR: UNMAPPED_KEEP_LAST,
            CONF_AWAY_BEHAVIOR: AWAY_PAUSE_AFTER_TIMEOUT,
            CONF_AWAY_TIMEOUT_SECONDS: 120.0,
            CONF_VOLUME_RAMP_MS: 250.0,
            CONF_RESTORE_VOLUMES_ON_STOP: True,
        },
    )
    assert result_empty["type"] is FlowResultType.FORM
    assert result_empty["errors"] == {CONF_MEDIA_PLAYERS: "no_players_selected"}

    # Valid submission saves cleaned options and converts numeric fields to int
    result_ok = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_MEDIA_PLAYERS: [p1, p2],
            CONF_LOCATION_SENSOR: "sensor.drew_fusion_area",
            CONF_PERSON_ENTITY: "person.drew",
            CONF_DWELL_SECONDS: 7.0,
            CONF_UNMAPPED_ROOM_BEHAVIOR: UNMAPPED_SILENCE_ALL,
            CONF_AWAY_BEHAVIOR: AWAY_PAUSE_IMMEDIATELY,
            CONF_AWAY_TIMEOUT_SECONDS: 60.0,
            CONF_VOLUME_RAMP_MS: 800.0,
            CONF_RESTORE_VOLUMES_ON_STOP: False,
        },
    )
    assert result_ok["type"] is FlowResultType.CREATE_ENTRY
    assert result_ok["data"] == {
        CONF_MEDIA_PLAYERS: [p1, p2],
        CONF_LOCATION_SENSOR: "sensor.drew_fusion_area",
        CONF_PERSON_ENTITY: "person.drew",
        CONF_DWELL_SECONDS: 7,
        CONF_UNMAPPED_ROOM_BEHAVIOR: UNMAPPED_SILENCE_ALL,
        CONF_AWAY_BEHAVIOR: AWAY_PAUSE_IMMEDIATELY,
        CONF_AWAY_TIMEOUT_SECONDS: 60,
        CONF_VOLUME_RAMP_MS: 800,
        CONF_RESTORE_VOLUMES_ON_STOP: False,
    }
    assert isinstance(result_ok["data"][CONF_DWELL_SECONDS], int)
    assert isinstance(result_ok["data"][CONF_AWAY_TIMEOUT_SECONDS], int)
    assert isinstance(result_ok["data"][CONF_VOLUME_RAMP_MS], int)

    # Re-opening options flow -> general reflects previously saved options
    menu_reopen = await hass.config_entries.options.async_init(entry.entry_id)
    result_reopen = await hass.config_entries.options.async_configure(
        menu_reopen["flow_id"],
        {"next_step_id": "general"},
    )
    assert result_reopen["type"] is FlowResultType.FORM
    reopen_defaults = {
        key.schema: key.default() if callable(key.default) else key.description
        for key in result_reopen["data_schema"].schema
    }
    assert reopen_defaults[CONF_MEDIA_PLAYERS] == [p1, p2]
    assert reopen_defaults[CONF_LOCATION_SENSOR] == "sensor.drew_fusion_area"
    assert reopen_defaults[CONF_DWELL_SECONDS] == 7
    assert reopen_defaults[CONF_UNMAPPED_ROOM_BEHAVIOR] == UNMAPPED_SILENCE_ALL
    assert reopen_defaults[CONF_AWAY_BEHAVIOR] == AWAY_PAUSE_IMMEDIATELY
    assert reopen_defaults[CONF_AWAY_TIMEOUT_SECONDS] == 60
    assert reopen_defaults[CONF_VOLUME_RAMP_MS] == 800
    assert reopen_defaults[CONF_RESTORE_VOLUMES_ON_STOP] is False


async def test_options_flow_without_person_and_clearing_person(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Options flow handles absent person_entity and clearing a previously set one."""
    area = create_area(hass, "Man Cave")
    p1 = setup_mock_media_player(hass, "manlydoot", area_id=area.id)
    hass.states.async_set("sensor.drew_current_area", "Man Cave")
    hass.states.async_set("person.drew", "home")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p1],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_PERSON_ENTITY: "person.drew",
        },
    )
    entry.add_to_hass(hass)

    # Clear person_entity by omitting it
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        menu["flow_id"],
        {"next_step_id": "general"},
    )
    result_cleared = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_MEDIA_PLAYERS: [p1],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_DWELL_SECONDS: DEFAULT_DWELL_SECONDS,
            CONF_UNMAPPED_ROOM_BEHAVIOR: DEFAULT_UNMAPPED_ROOM_BEHAVIOR,
            CONF_AWAY_BEHAVIOR: DEFAULT_AWAY_BEHAVIOR,
            CONF_AWAY_TIMEOUT_SECONDS: DEFAULT_AWAY_TIMEOUT_SECONDS,
            CONF_VOLUME_RAMP_MS: DEFAULT_VOLUME_RAMP_MS,
            CONF_RESTORE_VOLUMES_ON_STOP: DEFAULT_RESTORE_VOLUMES_ON_STOP,
        },
    )
    assert result_cleared["type"] is FlowResultType.CREATE_ENTRY
    assert result_cleared["data"][CONF_PERSON_ENTITY] is None

    # Re-open with cleared person_entity -> suggested_value is None
    menu_reopen = await hass.config_entries.options.async_init(entry.entry_id)
    result_reopen = await hass.config_entries.options.async_configure(
        menu_reopen["flow_id"],
        {"next_step_id": "general"},
    )
    assert result_reopen["type"] is FlowResultType.FORM
    person_key = next(
        k for k in result_reopen["data_schema"].schema if k.schema == CONF_PERSON_ENTITY
    )
    assert person_key.description == {"suggested_value": None}


async def test_options_flow_floor_players_and_area_backups_preserve_options(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """Options menu floor_players and area_backups save, filter, and preserve options."""
    floor_up = create_floor(hass, "Upstairs", level=2)
    floor_down = create_floor(hass, "Downstairs", level=1)

    man_cave = create_area(hass, "Man Cave", floor_id=floor_down.floor_id)
    kitchen = create_area(hass, "Kitchen", floor_id=floor_down.floor_id)
    hallway = create_area(hass, "Hallway", floor_id=floor_up.floor_id)
    closet = create_area(hass, "Closet", floor_id=floor_up.floor_id)

    bermuda_entry.runtime_data = SimpleNamespace(
        scanners={
            "cave_proxy": SimpleNamespace(area_id=man_cave.id),
            "hallway_proxy": SimpleNamespace(area_id=hallway.id),
        }
    )

    p_cave = setup_mock_media_player(
        hass, "manlydoot", name="Man Cave Speaker", area_id=man_cave.id
    )
    p_kitchen = setup_mock_media_player(
        hass, "yummydoot", name="Kitchen Speaker", area_id=kitchen.id
    )
    p_floor_down = setup_mock_media_player(hass, "downstairs_sub", name="Downstairs Sub")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p_cave, p_kitchen],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={
            CONF_DWELL_SECONDS: 5,
        },
    )
    entry.add_to_hass(hass)

    # 1. Configure floor_players
    menu1 = await hass.config_entries.options.async_init(entry.entry_id)
    floor_form = await hass.config_entries.options.async_configure(
        menu1["flow_id"],
        {"next_step_id": "floor_players"},
    )
    assert floor_form["type"] is FlowResultType.FORM
    assert floor_form["step_id"] == "floor_players"
    floor_keys = [k.schema for k in floor_form["data_schema"].schema]
    assert floor_keys == [floor_down.name, floor_up.name]  # human-readable names, sorted

    floor_saved = await hass.config_entries.options.async_configure(
        floor_form["flow_id"],
        user_input={
            floor_down.name: [p_floor_down],
            floor_up.name: [],
        },
    )
    assert floor_saved["type"] is FlowResultType.CREATE_ENTRY
    assert floor_saved["data"] == {
        CONF_DWELL_SECONDS: 5,
        CONF_FLOOR_MEDIA_PLAYERS: {floor_down.floor_id: [p_floor_down]},
    }

    # Re-opening floor_players pre-populates suggested_value on the floor name key
    menu1_reopen = await hass.config_entries.options.async_init(entry.entry_id)
    floor_reopen = await hass.config_entries.options.async_configure(
        menu1_reopen["flow_id"],
        {"next_step_id": "floor_players"},
    )
    floor_suggested = {k.schema: k.description for k in floor_reopen["data_schema"].schema}
    assert floor_suggested[floor_down.name] == {"suggested_value": [p_floor_down]}
    assert floor_suggested[floor_up.name] == {"suggested_value": []}

    # 2. Configure area_backups -> only Hallway (non-audio BLE proxy area) appears
    menu2 = await hass.config_entries.options.async_init(entry.entry_id)
    backup_form = await hass.config_entries.options.async_configure(
        menu2["flow_id"],
        {"next_step_id": "area_backups"},
    )
    assert backup_form["type"] is FlowResultType.FORM
    assert backup_form["step_id"] == "area_backups"
    assert backup_form["description_placeholders"] == {"status_message": ""}
    backup_keys = [k.schema for k in backup_form["data_schema"].schema]
    assert backup_keys == [hallway.name]
    assert man_cave.name not in backup_keys
    assert kitchen.name not in backup_keys
    assert closet.name not in backup_keys

    backup_selector = backup_form["data_schema"].schema[
        next(k for k in backup_form["data_schema"].schema)
    ]
    assert backup_selector.config["options"] == [
        {"value": p_cave, "label": "Man Cave Speaker"},
        {"value": p_kitchen, "label": "Kitchen Speaker"},
    ]

    backup_saved = await hass.config_entries.options.async_configure(
        backup_form["flow_id"],
        user_input={hallway.name: p_kitchen},
    )
    assert backup_saved["type"] is FlowResultType.CREATE_ENTRY
    assert backup_saved["data"] == {
        CONF_DWELL_SECONDS: 5,
        CONF_FLOOR_MEDIA_PLAYERS: {floor_down.floor_id: [p_floor_down]},
        CONF_AREA_BACKUP_PLAYERS: {hallway.id: p_kitchen},
    }

    # Re-opening area_backups pre-populates suggested_value on the area name key
    menu2_reopen = await hass.config_entries.options.async_init(entry.entry_id)
    backup_reopen = await hass.config_entries.options.async_configure(
        menu2_reopen["flow_id"],
        {"next_step_id": "area_backups"},
    )
    hallway_key = next(k for k in backup_reopen["data_schema"].schema)
    assert hallway_key.schema == hallway.name
    assert hallway_key.description == {"suggested_value": p_kitchen}

    # 3. Updating general options preserves floor_media_players and prunes removed backup players
    menu3 = await hass.config_entries.options.async_init(entry.entry_id)
    general_form = await hass.config_entries.options.async_configure(
        menu3["flow_id"],
        {"next_step_id": "general"},
    )
    general_saved = await hass.config_entries.options.async_configure(
        general_form["flow_id"],
        user_input={
            CONF_MEDIA_PLAYERS: [p_cave],  # removed p_kitchen!
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
            CONF_DWELL_SECONDS: 6,
            CONF_UNMAPPED_ROOM_BEHAVIOR: UNMAPPED_KEEP_LAST,
            CONF_AWAY_BEHAVIOR: AWAY_PAUSE_AFTER_TIMEOUT,
            CONF_AWAY_TIMEOUT_SECONDS: 300,
            CONF_VOLUME_RAMP_MS: 500,
            CONF_RESTORE_VOLUMES_ON_STOP: True,
        },
    )
    assert general_saved["type"] is FlowResultType.CREATE_ENTRY
    assert general_saved["data"][CONF_FLOOR_MEDIA_PLAYERS] == {floor_down.floor_id: [p_floor_down]}
    assert CONF_AREA_BACKUP_PLAYERS not in general_saved["data"]

    # 4. Clearing floor_players removes CONF_FLOOR_MEDIA_PLAYERS cleanly
    menu4 = await hass.config_entries.options.async_init(entry.entry_id)
    floor_form2 = await hass.config_entries.options.async_configure(
        menu4["flow_id"],
        {"next_step_id": "floor_players"},
    )
    floor_cleared = await hass.config_entries.options.async_configure(
        floor_form2["flow_id"],
        user_input={},
    )
    assert floor_cleared["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_FLOOR_MEDIA_PLAYERS not in floor_cleared["data"]


async def test_options_flow_empty_floors_and_no_unmapped_areas(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
) -> None:
    """floor_players and area_backups render cleanly when empty."""
    man_cave = create_area(hass, "Man Cave")
    p_cave = setup_mock_media_player(hass, "manlydoot", area_id=man_cave.id)
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p_cave],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
    )
    entry.add_to_hass(hass)

    menu1 = await hass.config_entries.options.async_init(entry.entry_id)
    floor_form = await hass.config_entries.options.async_configure(
        menu1["flow_id"],
        {"next_step_id": "floor_players"},
    )
    assert floor_form["type"] is FlowResultType.FORM
    assert floor_form["data_schema"].schema == {}
    floor_done = await hass.config_entries.options.async_configure(floor_form["flow_id"], {})
    assert floor_done["type"] is FlowResultType.CREATE_ENTRY

    menu2 = await hass.config_entries.options.async_init(entry.entry_id)
    backup_form = await hass.config_entries.options.async_configure(
        menu2["flow_id"],
        {"next_step_id": "area_backups"},
    )
    assert backup_form["type"] is FlowResultType.FORM
    assert backup_form["data_schema"].schema == {}
    backup_done = await hass.config_entries.options.async_configure(backup_form["flow_id"], {})
    assert backup_done["type"] is FlowResultType.CREATE_ENTRY


def test_translations_and_menu_options_stay_in_sync() -> None:
    """strings.json and translations/en.json are identical and match OPTIONS_MENU_OPTIONS."""
    component_dir = Path(__file__).resolve().parent.parent / "custom_components" / "bermuda_music"
    strings_raw = (component_dir / "strings.json").read_text(encoding="utf-8")
    en_raw = (component_dir / "translations" / "en.json").read_text(encoding="utf-8")
    assert strings_raw == en_raw

    strings_data = json.loads(strings_raw)
    init_step = strings_data["options"]["step"]["init"]
    assert init_step["menu_options"] == OPTIONS_MENU_OPTIONS
    for step_id in OPTIONS_MENU_OPTIONS:
        assert step_id in strings_data["options"]["step"]
        assert strings_data["options"]["step"][step_id]["title"]


def test_duplicate_floor_and_area_labels_are_disambiguated() -> None:
    """Duplicate display names fall back to appending the registry ID."""
    from types import SimpleNamespace

    from custom_components.bermuda_music.config_flow import (
        _build_area_label_pairs,
        _build_floor_label_pairs,
    )

    floors = [
        SimpleNamespace(floor_id="main_1", name="Main"),
        SimpleNamespace(floor_id="main_2", name="Main"),
        SimpleNamespace(floor_id="attic", name="Attic"),
    ]
    assert _build_floor_label_pairs(floors) == [
        ("Main (main_1)", "main_1"),
        ("Main (main_2)", "main_2"),
        ("Attic", "attic"),
    ]

    areas = [
        SimpleNamespace(id="bath_1", name="Bathroom"),
        SimpleNamespace(id="bath_2", name="Bathroom"),
        SimpleNamespace(id="den", name="Den"),
    ]
    assert _build_area_label_pairs(areas) == [
        ("Bathroom (bath_1)", "bath_1"),
        ("Bathroom (bath_2)", "bath_2"),
        ("Den", "den"),
    ]


async def test_async_get_bermuda_proxy_area_ids_via_bluetooth_scanners(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bluetooth scanner MACs resolve via CONNECTION_BLUETOOTH and CONNECTION_NETWORK_MAC."""
    hallway = create_area(hass, "Hallway")
    garage = create_area(hass, "Garage")
    _orphan_area = create_area(hass, "Unassigned")

    bt_entry = MockConfigEntry(domain="bluetooth", title="BT Proxy 1")
    bt_entry.add_to_hass(hass)
    esp_entry = MockConfigEntry(domain="esphome", title="ESP Proxy 2")
    esp_entry.add_to_hass(hass)

    dev_reg = dr.async_get(hass)
    dev_bt = dev_reg.async_get_or_create(
        config_entry_id=bt_entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, "18:74:2E:E3:39:5E")},
        name="Hallway Proxy",
    )
    dev_reg.async_update_device(dev_bt.id, area_id=hallway.id)

    dev_esp = dev_reg.async_get_or_create(
        config_entry_id=esp_entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, "56:43:61:ee:47:25")},
        name="Garage Proxy",
    )
    dev_reg.async_update_device(dev_esp.id, area_id=garage.id)

    dev_reg.async_get_or_create(
        config_entry_id=bt_entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, "AA:BB:CC:DD:EE:FF")},
        name="No Area Proxy",
    )

    fake_bt = SimpleNamespace(
        async_current_scanners=lambda _hass: [
            SimpleNamespace(source="18:74:2e:e3:39:5e", name="Hallway Proxy"),
            SimpleNamespace(source="56:43:61:EE:47:25", name="Garage Proxy"),
            SimpleNamespace(source="AA:BB:CC:DD:EE:FF", name="No Area Proxy"),
        ]
    )
    monkeypatch.setitem(sys.modules, "homeassistant.components.bluetooth", fake_bt)

    assert async_get_bermuda_proxy_area_ids(hass) == {hallway.id, garage.id}


async def test_async_get_bermuda_proxy_area_ids_via_bermuda_coordinator(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bermuda coordinator scanners on runtime_data and hass.data resolve proxy areas."""
    foyer = create_area(hass, "Foyer")
    mudroom = create_area(hass, "Mudroom")
    porch = create_area(hass, "Porch")

    dev_reg = dr.async_get(hass)
    mudroom_dev = dev_reg.async_get_or_create(
        config_entry_id=bermuda_entry.entry_id,
        identifiers={(BERMUDA_DOMAIN, "mudroom_proxy")},
        name="Mudroom Proxy",
    )
    dev_reg.async_update_device(mudroom_dev.id, area_id=mudroom.id)

    bermuda_entry.runtime_data = SimpleNamespace(
        scanners={
            "foyer": SimpleNamespace(area_id=foyer.id),
            "mudroom": SimpleNamespace(area_id=None, device_id=mudroom_dev.id),
        }
    )
    hass.data[BERMUDA_DOMAIN] = {
        bermuda_entry.entry_id: SimpleNamespace(
            coordinator=SimpleNamespace(
                scanners=[SimpleNamespace(area_id=porch.id)],
            )
        )
    }

    fake_bt = SimpleNamespace(async_current_scanners=lambda _hass: [])
    monkeypatch.setitem(sys.modules, "homeassistant.components.bluetooth", fake_bt)

    assert async_get_bermuda_proxy_area_ids(hass) == {foyer.id, mudroom.id, porch.id}


async def test_area_backups_filters_only_non_audio_proxy_areas_and_preserves_existing(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only non-audio BLE proxy rooms (plus any existing unmapped backup) are shown."""
    man_cave = create_area(hass, "Man Cave")
    hallway = create_area(hass, "Hallway")
    closet = create_area(hass, "Closet")
    patio = create_area(hass, "Patio")

    p_cave = setup_mock_media_player(
        hass, "manlydoot", name="Man Cave Speaker", area_id=man_cave.id
    )
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    # Bluetooth scanners exist in Man Cave and Hallway; none in Closet or Patio
    bt_entry = MockConfigEntry(domain="bluetooth", title="BT Scanners")
    bt_entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    d_cave = dev_reg.async_get_or_create(
        config_entry_id=bt_entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, "BE:CE:D1:DC:71:16")},
        name="Manlydoot Proxy",
    )
    dev_reg.async_update_device(d_cave.id, area_id=man_cave.id)
    d_hall = dev_reg.async_get_or_create(
        config_entry_id=bt_entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, "40:B4:CD:73:CC:D7")},
        name="Hallway Proxy",
    )
    dev_reg.async_update_device(d_hall.id, area_id=hallway.id)

    fake_bt = SimpleNamespace(
        async_current_scanners=lambda _hass: [
            SimpleNamespace(source="BE:CE:D1:DC:71:16"),
            SimpleNamespace(source="40:B4:CD:73:CC:D7"),
        ]
    )
    monkeypatch.setitem(sys.modules, "homeassistant.components.bluetooth", fake_bt)

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p_cave],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={
            CONF_DWELL_SECONDS: 4,
            CONF_AREA_BACKUP_PLAYERS: {patio.id: p_cave},
        },
    )
    entry.add_to_hass(hass)

    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        menu["flow_id"],
        {"next_step_id": "area_backups"},
    )
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "area_backups"
    assert form["description_placeholders"] == {"status_message": ""}
    keys = [k.schema for k in form["data_schema"].schema]
    assert keys == [hallway.name, patio.name]
    assert man_cave.name not in keys
    assert closet.name not in keys


async def test_area_backups_empty_when_all_proxy_rooms_have_speakers(
    hass: HomeAssistant,
    bermuda_entry: MockConfigEntry,
    mock_setup_entry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When all BLE proxy rooms already have speakers, show clear message and preserve options."""
    man_cave = create_area(hass, "Man Cave")
    _closet = create_area(hass, "Closet")  # no speaker, no BLE proxy -> excluded

    p_cave = setup_mock_media_player(hass, "manlydoot", area_id=man_cave.id)
    p_floor = setup_mock_media_player(hass, "whole_home")
    hass.states.async_set("sensor.drew_current_area", "Man Cave")

    bermuda_entry.runtime_data = SimpleNamespace(
        scanners={"cave_proxy": SimpleNamespace(area_id=man_cave.id)}
    )
    fake_bt = SimpleNamespace(async_current_scanners=lambda _hass: [])
    monkeypatch.setitem(sys.modules, "homeassistant.components.bluetooth", fake_bt)

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Drew Music",
        data={
            CONF_NAME: "Drew Music",
            CONF_MEDIA_PLAYERS: [p_cave],
            CONF_LOCATION_SENSOR: "sensor.drew_current_area",
        },
        options={
            CONF_DWELL_SECONDS: 7,
            CONF_FLOOR_MEDIA_PLAYERS: {"downstairs": [p_floor]},
        },
    )
    entry.add_to_hass(hass)

    menu = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        menu["flow_id"],
        {"next_step_id": "area_backups"},
    )
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "area_backups"
    assert form["data_schema"].schema == {}
    assert (
        "All Bermuda BLE proxy rooms already have an assigned speaker"
        in form["description_placeholders"]["status_message"]
    )

    done = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["data"] == {
        CONF_DWELL_SECONDS: 7,
        CONF_FLOOR_MEDIA_PLAYERS: {"downstairs": [p_floor]},
    }
