"""Config flow for Helpmeet: Bermuda Music."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.util import slugify

from .const import (
    AWAY_BEHAVIORS,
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
    UNMAPPED_ROOM_BEHAVIORS,
)

_LOGGER = logging.getLogger(__name__)

OPTIONS_MENU_OPTIONS: dict[str, str] = {
    "general": "General & Room Tracking",
    "floor_players": "Floor Media Players",
    "area_backups": "Non-audio room targets",
}


def _build_floor_label_pairs(floors: list[fr.FloorEntry]) -> list[tuple[str, str]]:
    """Return (display_label, floor_id) pairs for Home Assistant floors."""
    base_names = [f.name or f.floor_id for f in floors]
    counts = Counter(base_names)
    return [
        (f"{name} ({f.floor_id})" if counts[name] > 1 else name, f.floor_id)
        for f, name in zip(floors, base_names, strict=True)
    ]


def _build_area_label_pairs(areas: list[ar.AreaEntry]) -> list[tuple[str, str]]:
    """Return (display_label, area_id) pairs for Home Assistant areas."""
    base_names = [a.name or a.id for a in areas]
    counts = Counter(base_names)
    return [
        (f"{name} ({a.id})" if counts[name] > 1 else name, a.id)
        for a, name in zip(areas, base_names, strict=True)
    ]


def _is_bermuda_available(hass: HomeAssistant) -> bool:
    """Return True if Bermuda BLE Trilateration is loaded or configured."""
    return BERMUDA_DOMAIN in hass.config.components or bool(
        hass.config_entries.async_entries(BERMUDA_DOMAIN)
    )


def _get_bluetooth_scanners(hass: HomeAssistant) -> list[Any]:
    """Return active Home Assistant Bluetooth scanners, or [] if unavailable."""
    try:
        from homeassistant.components import bluetooth
    except Exception:
        return []
    try:
        return list(bluetooth.async_current_scanners(hass))
    except Exception:
        return []


def _lookup_device_areas_by_mac(
    dev_reg: dr.DeviceRegistry,
    source: str,
) -> set[str]:
    """Resolve Home Assistant Area IDs for devices matching a scanner MAC address."""
    raw = source.strip()
    if not raw:
        return set()

    formatted = dr.format_mac(raw)
    mac_variants = {raw, formatted, formatted.lower(), formatted.upper()}
    connections = {
        (conn_type, mac)
        for mac in mac_variants
        for conn_type in (dr.CONNECTION_BLUETOOTH, dr.CONNECTION_NETWORK_MAC)
    }

    if hasattr(dev_reg, "async_get_devices"):
        devices = dev_reg.async_get_devices(connections=connections)
    else:
        devices = [
            dev
            for conn in connections
            if (dev := dev_reg.async_get_device(connections={conn})) is not None
        ]

    return {device.area_id for device in devices if device.area_id}


@callback
def async_get_bermuda_proxy_area_ids(hass: HomeAssistant) -> set[str]:
    """Return Home Assistant Area IDs that contain a Bermuda BLE proxy scanner."""
    proxy_area_ids: set[str] = set()
    dev_reg = dr.async_get(hass)
    scanner_sources: set[str] = set()

    # Strategy 1: Live Bermuda coordinator / runtime_data scanners
    coordinator_candidates: list[Any] = []
    for entry in hass.config_entries.async_entries(BERMUDA_DOMAIN):
        runtime_data = getattr(entry, "runtime_data", None)
        if runtime_data is not None:
            coordinator_candidates.append(runtime_data)
            inner_coord = getattr(runtime_data, "coordinator", None)
            if inner_coord is not None:
                coordinator_candidates.append(inner_coord)

    domain_data = hass.data.get(BERMUDA_DOMAIN)
    if isinstance(domain_data, Mapping):
        for val in domain_data.values():
            coordinator_candidates.append(val)
            inner_coord = getattr(val, "coordinator", None)
            if inner_coord is not None:
                coordinator_candidates.append(inner_coord)
    elif domain_data is not None:
        coordinator_candidates.append(domain_data)

    for candidate in coordinator_candidates:
        scanners = getattr(candidate, "scanners", None)
        if scanners is None:
            continue
        scanner_objs = scanners.values() if isinstance(scanners, Mapping) else scanners
        if not isinstance(scanner_objs, Iterable) or isinstance(scanner_objs, (str, bytes)):
            continue
        for scanner in scanner_objs:
            if isinstance(scanner, Mapping):
                area_id = scanner.get("area_id")
                device_id = scanner.get("device_id")
                source = scanner.get("source")
            else:
                area_id = getattr(scanner, "area_id", None)
                device_id = getattr(scanner, "device_id", None)
                source = getattr(scanner, "source", None)

            if isinstance(area_id, str) and area_id:
                proxy_area_ids.add(area_id)
            elif isinstance(device_id, str) and device_id:
                device = dev_reg.async_get(device_id)
                if device is not None and device.area_id:
                    proxy_area_ids.add(device.area_id)
            if isinstance(source, str) and source.strip():
                scanner_sources.add(source.strip())

    # Strategy 2: Home Assistant Bluetooth component active scanners
    for bt_scanner in _get_bluetooth_scanners(hass):
        source = getattr(bt_scanner, "source", None)
        if isinstance(source, str) and source.strip():
            scanner_sources.add(source.strip())

    for source in scanner_sources:
        proxy_area_ids.update(_lookup_device_areas_by_mac(dev_reg, source))

    # Strategy 3: Fallback via Bermuda *_distance_to_<scanner> entities if 1 & 2 found none
    if not proxy_area_ids:
        ent_reg = er.async_get(hass)
        scanner_slugs: set[str] = set()
        for ent in ent_reg.entities.values():
            if ent.platform != BERMUDA_DOMAIN:
                continue
            for candidate_str in (ent.entity_id, ent.unique_id or ""):
                if (
                    "_distance_to_" in candidate_str
                    and "_unfiltered_distance_to_" not in candidate_str
                ):
                    slug_part = candidate_str.split("_distance_to_", 1)[1].strip()
                    if slug_part:
                        scanner_slugs.add(slug_part)
        if scanner_slugs:
            for device in dev_reg.devices.values():
                if not device.area_id:
                    continue
                device_name = device.name_by_user or device.name or ""
                if device_name and slugify(device_name) in scanner_slugs:
                    proxy_area_ids.add(device.area_id)

    return proxy_area_ids


def _resolve_player_area(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the Area ID assigned to the media player entity or its device."""
    ent_reg = er.async_get(hass)
    ent_entry = ent_reg.async_get(entity_id)
    if ent_entry is None:
        return None
    if ent_entry.area_id:
        return ent_entry.area_id
    if ent_entry.device_id:
        dev_reg = dr.async_get(hass)
        device = dev_reg.async_get(ent_entry.device_id)
        if device is not None and device.area_id:
            return device.area_id
    return None


def _player_has_area(hass: HomeAssistant, entity_id: str) -> bool:
    """Return True if the media player or its device is assigned to an Area."""
    return _resolve_player_area(hass, entity_id) is not None


def _player_label(hass: HomeAssistant, entity_id: str) -> str:
    """Return friendly name for entity_id, falling back to entity_id."""
    state = hass.states.get(entity_id)
    if state is not None:
        friendly_name = state.attributes.get("friendly_name")
        if isinstance(friendly_name, str) and friendly_name:
            return friendly_name
    return entity_id


def _validate_inputs(
    hass: HomeAssistant,
    players: list[str],
    location_sensor: Any,
) -> dict[str, str]:
    """Validate selected media players and location sensor."""
    errors: dict[str, str] = {}

    if not players:
        errors[CONF_MEDIA_PLAYERS] = "no_players_selected"
    elif any(not _player_has_area(hass, eid) for eid in players):
        errors[CONF_MEDIA_PLAYERS] = "player_missing_area"

    if not isinstance(location_sensor, str) or not location_sensor.strip():
        errors[CONF_LOCATION_SENSOR] = "invalid_sensor"

    return errors


def _warn_non_groupable_players(hass: HomeAssistant, players: list[str]) -> None:
    """Log a warning for any player whose state exists and lacks GROUPING support."""
    for entity_id in players:
        state = hass.states.get(entity_id)
        if state is None:
            continue
        supported = state.attributes.get(ATTR_SUPPORTED_FEATURES) or 0
        if not (int(supported) & MediaPlayerEntityFeature.GROUPING):
            _LOGGER.warning(
                "Media player %s does not advertise GROUPING support; "
                "it may be skipped from grouped playback sessions",
                entity_id,
            )


def _user_schema() -> vol.Schema:
    """Build the initial config flow schema."""
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=DEFAULT_NAME): TextSelector(),
            vol.Required(CONF_MEDIA_PLAYERS): EntitySelector(
                EntitySelectorConfig(domain="media_player", multiple=True)
            ),
            vol.Required(CONF_LOCATION_SENSOR): EntitySelector(
                EntitySelectorConfig(domain="sensor")
            ),
            vol.Optional(CONF_PERSON_ENTITY): EntitySelector(EntitySelectorConfig(domain="person")),
        }
    )


class BermudaMusicConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Helpmeet: Bermuda Music."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        if not _is_bermuda_available(self.hass):
            return self.async_abort(reason="bermuda_not_installed")

        errors: dict[str, str] = {}
        schema = _user_schema()

        if user_input is not None:
            players: list[str] = list(user_input.get(CONF_MEDIA_PLAYERS, []))
            location_sensor = user_input.get(CONF_LOCATION_SENSOR)
            errors = _validate_inputs(self.hass, players, location_sensor)

            if not errors:
                _warn_non_groupable_players(self.hass, players)
                data: dict[str, Any] = {
                    CONF_NAME: user_input[CONF_NAME],
                    CONF_MEDIA_PLAYERS: players,
                    CONF_LOCATION_SENSOR: location_sensor,
                }
                person_entity = user_input.get(CONF_PERSON_ENTITY)
                if person_entity:
                    data[CONF_PERSON_ENTITY] = person_entity

                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data=data,
                )

            schema = self.add_suggested_values_to_schema(schema, user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create the options flow."""
        return BermudaMusicOptionsFlow()


class BermudaMusicOptionsFlow(OptionsFlow):
    """Handle options flow for Helpmeet: Bermuda Music."""

    def _effective_options(self) -> dict[str, Any]:
        """Return merged config entry data and options."""
        return {
            **self.config_entry.data,
            **self.config_entry.options,
        }

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=dict(OPTIONS_MENU_OPTIONS),
        )

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage general speakers, tracking, dwell, and transition options."""
        effective = self._effective_options()
        errors: dict[str, str] = {}

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MEDIA_PLAYERS,
                    default=effective.get(CONF_MEDIA_PLAYERS, []),
                ): EntitySelector(EntitySelectorConfig(domain="media_player", multiple=True)),
                vol.Required(
                    CONF_LOCATION_SENSOR,
                    default=effective.get(CONF_LOCATION_SENSOR, ""),
                ): EntitySelector(EntitySelectorConfig(domain="sensor")),
                vol.Optional(
                    CONF_PERSON_ENTITY,
                    description={"suggested_value": effective.get(CONF_PERSON_ENTITY)},
                ): EntitySelector(EntitySelectorConfig(domain="person")),
                vol.Required(
                    CONF_DWELL_SECONDS,
                    default=effective.get(CONF_DWELL_SECONDS, DEFAULT_DWELL_SECONDS),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=60,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                ),
                vol.Required(
                    CONF_UNMAPPED_ROOM_BEHAVIOR,
                    default=effective.get(
                        CONF_UNMAPPED_ROOM_BEHAVIOR, DEFAULT_UNMAPPED_ROOM_BEHAVIOR
                    ),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=list(UNMAPPED_ROOM_BEHAVIORS),
                        translation_key="unmapped_room_behavior",
                    )
                ),
                vol.Required(
                    CONF_AWAY_BEHAVIOR,
                    default=effective.get(CONF_AWAY_BEHAVIOR, DEFAULT_AWAY_BEHAVIOR),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=list(AWAY_BEHAVIORS),
                        translation_key="away_behavior",
                    )
                ),
                vol.Required(
                    CONF_AWAY_TIMEOUT_SECONDS,
                    default=effective.get(CONF_AWAY_TIMEOUT_SECONDS, DEFAULT_AWAY_TIMEOUT_SECONDS),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=3600,
                        step=10,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                ),
                vol.Required(
                    CONF_VOLUME_RAMP_MS,
                    default=effective.get(CONF_VOLUME_RAMP_MS, DEFAULT_VOLUME_RAMP_MS),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=5000,
                        step=50,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="ms",
                    )
                ),
                vol.Required(
                    CONF_RESTORE_VOLUMES_ON_STOP,
                    default=effective.get(
                        CONF_RESTORE_VOLUMES_ON_STOP, DEFAULT_RESTORE_VOLUMES_ON_STOP
                    ),
                ): BooleanSelector(),
            }
        )

        if user_input is not None:
            players: list[str] = list(user_input.get(CONF_MEDIA_PLAYERS, []))
            location_sensor = user_input.get(CONF_LOCATION_SENSOR)
            errors = _validate_inputs(self.hass, players, location_sensor)

            if not errors:
                _warn_non_groupable_players(self.hass, players)
                cleaned: dict[str, Any] = {
                    CONF_MEDIA_PLAYERS: players,
                    CONF_LOCATION_SENSOR: location_sensor,
                    CONF_DWELL_SECONDS: int(user_input[CONF_DWELL_SECONDS]),
                    CONF_UNMAPPED_ROOM_BEHAVIOR: user_input[CONF_UNMAPPED_ROOM_BEHAVIOR],
                    CONF_AWAY_BEHAVIOR: user_input[CONF_AWAY_BEHAVIOR],
                    CONF_AWAY_TIMEOUT_SECONDS: int(user_input[CONF_AWAY_TIMEOUT_SECONDS]),
                    CONF_VOLUME_RAMP_MS: int(user_input[CONF_VOLUME_RAMP_MS]),
                    CONF_RESTORE_VOLUMES_ON_STOP: bool(user_input[CONF_RESTORE_VOLUMES_ON_STOP]),
                }
                person_entity = user_input.get(CONF_PERSON_ENTITY)
                if person_entity:
                    cleaned[CONF_PERSON_ENTITY] = person_entity
                elif CONF_PERSON_ENTITY in self.config_entry.data:
                    cleaned[CONF_PERSON_ENTITY] = None

                existing_floors = effective.get(CONF_FLOOR_MEDIA_PLAYERS)
                if isinstance(existing_floors, dict) and existing_floors:
                    cleaned[CONF_FLOOR_MEDIA_PLAYERS] = {
                        str(fid): list(eids) for fid, eids in existing_floors.items() if eids
                    }

                existing_backups = effective.get(CONF_AREA_BACKUP_PLAYERS)
                if isinstance(existing_backups, dict) and existing_backups:
                    players_set = set(players)
                    pruned_backups = {
                        str(aid): str(eid)
                        for aid, eid in existing_backups.items()
                        if eid in players_set
                    }
                    if pruned_backups:
                        cleaned[CONF_AREA_BACKUP_PLAYERS] = pruned_backups

                return self.async_create_entry(title="", data=cleaned)

            schema = self.add_suggested_values_to_schema(schema, user_input)

        return self.async_show_form(
            step_id="general",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_floor_players(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Assign whole-floor media players for each Home Assistant Floor."""
        effective = self._effective_options()
        existing_floors: dict[str, list[str]] = (
            dict(effective.get(CONF_FLOOR_MEDIA_PLAYERS, {}))
            if isinstance(effective.get(CONF_FLOOR_MEDIA_PLAYERS), dict)
            else {}
        )
        floors = sorted(
            fr.async_get(self.hass).async_list_floors(),
            key=lambda f: f.name.lower(),
        )
        floor_pairs = _build_floor_label_pairs(floors)

        fields: dict[Any, Any] = {}
        for label, floor_id in floor_pairs:
            suggested = list(existing_floors.get(floor_id, []))
            fields[
                vol.Optional(
                    label,
                    description={"suggested_value": suggested},
                )
            ] = EntitySelector(EntitySelectorConfig(domain="media_player", multiple=True))

        if user_input is not None:
            floor_map: dict[str, list[str]] = {}
            all_selected: list[str] = []
            for label, floor_id in floor_pairs:
                selected = user_input.get(label)
                if isinstance(selected, list) and selected:
                    player_list = [str(eid) for eid in selected if eid]
                    if player_list:
                        floor_map[floor_id] = player_list
                        all_selected.extend(player_list)

            _warn_non_groupable_players(self.hass, all_selected)
            cleaned = dict(self.config_entry.options)
            if floor_map:
                cleaned[CONF_FLOOR_MEDIA_PLAYERS] = floor_map
            else:
                cleaned.pop(CONF_FLOOR_MEDIA_PLAYERS, None)
            return self.async_create_entry(title="", data=cleaned)

        return self.async_show_form(
            step_id="floor_players",
            data_schema=vol.Schema(fields),
        )

    async def async_step_area_backups(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Assign optional target speakers for non-audio Bermuda BLE proxy rooms."""
        effective = self._effective_options()
        configured_players: list[str] = list(effective.get(CONF_MEDIA_PLAYERS, []))
        configured_set = set(configured_players)
        covered_area_ids = {
            area_id
            for eid in configured_players
            if (area_id := _resolve_player_area(self.hass, eid)) is not None
        }

        proxy_area_ids = async_get_bermuda_proxy_area_ids(self.hass)

        existing_backups: dict[str, str] = (
            dict(effective.get(CONF_AREA_BACKUP_PLAYERS, {}))
            if isinstance(effective.get(CONF_AREA_BACKUP_PLAYERS), dict)
            else {}
        )

        non_audio_proxy_areas = sorted(
            (
                area
                for area in ar.async_get(self.hass).async_list_areas()
                if area.id not in covered_area_ids
                and (area.id in proxy_area_ids or area.id in existing_backups)
            ),
            key=lambda a: a.name.lower(),
        )
        area_pairs = _build_area_label_pairs(non_audio_proxy_areas)

        player_options = [
            SelectOptionDict(value=eid, label=_player_label(self.hass, eid))
            for eid in configured_players
        ]

        fields: dict[Any, Any] = {}
        if player_options:
            for label, area_id in area_pairs:
                existing = existing_backups.get(area_id)
                if existing and existing in configured_set:
                    key = vol.Optional(label, description={"suggested_value": existing})
                else:
                    key = vol.Optional(label)
                fields[key] = SelectSelector(
                    SelectSelectorConfig(
                        options=player_options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )

        if user_input is not None:
            backup_map: dict[str, str] = {}
            for label, area_id in area_pairs:
                selected = user_input.get(label)
                if isinstance(selected, str) and selected and selected in configured_set:
                    backup_map[area_id] = selected

            cleaned = dict(self.config_entry.options)
            if backup_map:
                cleaned[CONF_AREA_BACKUP_PLAYERS] = backup_map
            else:
                cleaned.pop(CONF_AREA_BACKUP_PLAYERS, None)
            return self.async_create_entry(title="", data=cleaned)

        if not non_audio_proxy_areas:
            if proxy_area_ids:
                status_message = (
                    "\n\nAll Bermuda BLE proxy rooms already have an assigned speaker — "
                    "there are no non-audio proxy rooms to configure."
                )
            else:
                status_message = "\n\nNo non-audio rooms with a Bermuda BLE proxy were detected."
        else:
            status_message = ""

        return self.async_show_form(
            step_id="area_backups",
            data_schema=vol.Schema(fields),
            description_placeholders={"status_message": status_message},
        )
