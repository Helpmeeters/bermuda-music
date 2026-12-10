"""Constants for the Helpmeet: Bermuda Music integration."""

from typing import Final

from homeassistant.const import CONF_NAME, Platform

__all__ = [
    "ATTR_ACTIVE_PLAYERS",
    "ATTR_AWAY",
    "ATTR_CURRENT_AREA_ID",
    "ATTR_CURRENT_AREA_NAME",
    "ATTR_CURRENT_FLOOR_ID",
    "ATTR_CURRENT_FLOOR_NAME",
    "ATTR_DETAILS_EXPANDED",
    "ATTR_GROUPED_PLAYERS",
    "ATTR_LEADER_PLAYER",
    "ATTR_MUTED_PLAYERS",
    "ATTR_ROOM_ALLOCATIONS",
    "AWAY_BEHAVIORS",
    "AWAY_PAUSE_AFTER_TIMEOUT",
    "AWAY_PAUSE_IMMEDIATELY",
    "AWAY_SILENCE_ALL",
    "BERMUDA_DOMAIN",
    "CONF_AREA_BACKUP_PLAYERS",
    "CONF_AWAY_BEHAVIOR",
    "CONF_AWAY_TIMEOUT_SECONDS",
    "CONF_DWELL_SECONDS",
    "CONF_FLOOR_MEDIA_PLAYERS",
    "CONF_LOCATION_SENSOR",
    "CONF_MEDIA_PLAYERS",
    "CONF_NAME",
    "CONF_PERSON_ENTITY",
    "CONF_RESTORE_VOLUMES_ON_STOP",
    "CONF_UNMAPPED_ROOM_BEHAVIOR",
    "CONF_VOLUME_RAMP_MS",
    "DATA_COORDINATORS",
    "DATA_OWNERSHIP",
    "DATA_SHUTDOWN_REGISTERED",
    "DATA_UI_STORE",
    "DEFAULT_AWAY_BEHAVIOR",
    "DEFAULT_AWAY_TIMEOUT_SECONDS",
    "DEFAULT_DWELL_SECONDS",
    "DEFAULT_NAME",
    "DEFAULT_RESTORE_VOLUMES_ON_STOP",
    "DEFAULT_UNMAPPED_ROOM_BEHAVIOR",
    "DEFAULT_VOLUME_LEVEL",
    "DEFAULT_VOLUME_RAMP_MS",
    "DOMAIN",
    "ECHO_SUPPRESSION_SECONDS",
    "ECHO_VOLUME_TOLERANCE",
    "INVALID_AREA_STATES",
    "PLATFORMS",
    "RAMP_STEP_INTERVAL_S",
    "REPAIR_PLAYER_MISSING",
    "REPAIR_PLAYER_NO_AREA",
    "ROLE_AREA",
    "ROLE_BACKUP",
    "ROLE_FLOOR",
    "ROLE_INACTIVE",
    "STORAGE_KEY_PREFIX",
    "STORAGE_VERSION",
    "UI_STORAGE_KEY",
    "UNMAPPED_KEEP_LAST",
    "UNMAPPED_ROOM_BEHAVIORS",
    "UNMAPPED_SILENCE_ALL",
]

DOMAIN: Final = "bermuda_music"
DEFAULT_NAME: Final = "Bermuda Music"
BERMUDA_DOMAIN: Final = "bermuda"

PLATFORMS: Final[list[Platform]] = [Platform.MEDIA_PLAYER, Platform.SENSOR]

# Config & options keys
CONF_MEDIA_PLAYERS: Final = "media_players"
CONF_LOCATION_SENSOR: Final = "location_sensor"
CONF_PERSON_ENTITY: Final = "person_entity"
CONF_DWELL_SECONDS: Final = "dwell_seconds"
CONF_UNMAPPED_ROOM_BEHAVIOR: Final = "unmapped_room_behavior"
CONF_AWAY_BEHAVIOR: Final = "away_behavior"
CONF_AWAY_TIMEOUT_SECONDS: Final = "away_timeout_seconds"
CONF_VOLUME_RAMP_MS: Final = "volume_ramp_ms"
CONF_RESTORE_VOLUMES_ON_STOP: Final = "restore_volumes_on_stop"
CONF_FLOOR_MEDIA_PLAYERS: Final = "floor_media_players"
CONF_AREA_BACKUP_PLAYERS: Final = "area_backup_players"

# Unmapped room behaviors
UNMAPPED_KEEP_LAST: Final = "keep_last"
UNMAPPED_SILENCE_ALL: Final = "silence_all"
UNMAPPED_ROOM_BEHAVIORS: Final = (UNMAPPED_KEEP_LAST, UNMAPPED_SILENCE_ALL)

# Away behaviors
AWAY_SILENCE_ALL: Final = "silence_all"
AWAY_PAUSE_IMMEDIATELY: Final = "pause_immediately"
AWAY_PAUSE_AFTER_TIMEOUT: Final = "pause_after_timeout"
AWAY_BEHAVIORS: Final = (
    AWAY_PAUSE_AFTER_TIMEOUT,
    AWAY_PAUSE_IMMEDIATELY,
    AWAY_SILENCE_ALL,
)

# Defaults
DEFAULT_DWELL_SECONDS: Final = 3
DEFAULT_UNMAPPED_ROOM_BEHAVIOR: Final = UNMAPPED_KEEP_LAST
DEFAULT_AWAY_BEHAVIOR: Final = AWAY_PAUSE_AFTER_TIMEOUT
DEFAULT_AWAY_TIMEOUT_SECONDS: Final = 300
DEFAULT_VOLUME_RAMP_MS: Final = 500
DEFAULT_RESTORE_VOLUMES_ON_STOP: Final = True
DEFAULT_VOLUME_LEVEL: Final = 0.35

INVALID_AREA_STATES: Final[frozenset[str]] = frozenset(
    {"unknown", "unavailable", "none", "", "away"}
)

# Volume controller constants
ECHO_SUPPRESSION_SECONDS: Final = 2.5
ECHO_VOLUME_TOLERANCE: Final = 0.02
RAMP_STEP_INTERVAL_S: Final = 0.08
STORAGE_VERSION: Final = 1
STORAGE_KEY_PREFIX: Final = f"{DOMAIN}_session"
UI_STORAGE_KEY: Final = f"{DOMAIN}_ui_state"

# Repair issue prefixes
REPAIR_PLAYER_MISSING: Final = "player_missing"
REPAIR_PLAYER_NO_AREA: Final = "player_no_area"

# Shared hass.data[DOMAIN] keys
DATA_OWNERSHIP: Final = "speaker_ownership"
DATA_COORDINATORS: Final = "coordinators"
DATA_SHUTDOWN_REGISTERED: Final = "shutdown_registered"
DATA_UI_STORE: Final = "ui_store"

# State / diagnostic attributes
ATTR_CURRENT_AREA_ID: Final = "current_area_id"
ATTR_CURRENT_AREA_NAME: Final = "current_area_name"
ATTR_CURRENT_FLOOR_ID: Final = "current_floor_id"
ATTR_CURRENT_FLOOR_NAME: Final = "current_floor_name"
ATTR_DETAILS_EXPANDED: Final = "details_expanded"
ATTR_ACTIVE_PLAYERS: Final = "active_players"
ATTR_LEADER_PLAYER: Final = "leader_player"
ATTR_GROUPED_PLAYERS: Final = "grouped_players"
ATTR_MUTED_PLAYERS: Final = "muted_players"
ATTR_AWAY: Final = "away"
ATTR_ROOM_ALLOCATIONS: Final = "room_allocations"

# Speaker allocation roles
ROLE_AREA: Final = "area"
ROLE_FLOOR: Final = "floor"
ROLE_BACKUP: Final = "backup"
ROLE_INACTIVE: Final = "inactive"
