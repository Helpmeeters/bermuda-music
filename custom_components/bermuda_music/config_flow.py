"""Config flow for Helpmeet: Bermuda Music."""

from __future__ import annotations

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
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)

from .const import (
    AWAY_BEHAVIORS,
    BERMUDA_DOMAIN,
    CONF_AWAY_BEHAVIOR,
    CONF_AWAY_TIMEOUT_SECONDS,
    CONF_DWELL_SECONDS,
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


def _is_bermuda_available(hass: HomeAssistant) -> bool:
    """Return True if Bermuda BLE Trilateration is loaded or configured."""
    return BERMUDA_DOMAIN in hass.config.components or bool(
        hass.config_entries.async_entries(BERMUDA_DOMAIN)
    )


def _player_has_area(hass: HomeAssistant, entity_id: str) -> bool:
    """Return True if the media player or its device is assigned to an Area."""
    ent_reg = er.async_get(hass)
    ent_entry = ent_reg.async_get(entity_id)
    if ent_entry is None:
        return False
    if ent_entry.area_id:
        return True
    if ent_entry.device_id:
        dev_reg = dr.async_get(hass)
        device = dev_reg.async_get(ent_entry.device_id)
        if device is not None and device.area_id:
            return True
    return False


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

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        effective: dict[str, Any] = {
            **self.config_entry.data,
            **self.config_entry.options,
        }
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

                return self.async_create_entry(title="", data=cleaned)

            schema = self.add_suggested_values_to_schema(schema, user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
        )
