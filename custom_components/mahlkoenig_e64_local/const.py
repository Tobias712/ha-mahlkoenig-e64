"""Constants for the Mahlkönig E64 WS (local) integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "mahlkoenig_e64_local"
MANUFACTURER: Final = "Mahlkönig"

# Config entry data
CONF_CERT_FINGERPRINT: Final = "cert_fingerprint"

# Options: how downloads are triggered
CONF_TRIGGER_MODE: Final = "trigger_mode"
TRIGGER_POWER: Final = "power"
TRIGGER_MOTION: Final = "motion"
TRIGGER_INTERVAL: Final = "interval"
TRIGGER_MODES: Final = (TRIGGER_POWER, TRIGGER_MOTION, TRIGGER_INTERVAL)

CONF_POWER_ENTITY: Final = "power_entity"
CONF_POWER_THRESHOLD: Final = "power_threshold"
DEFAULT_POWER_THRESHOLD: Final = 50  # W; standby is a few W, the motor several 100 W

CONF_MOTION_ENTITY: Final = "motion_entity"

CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_SCAN_INTERVAL: Final = 900  # s, interval mode
MIN_SCAN_INTERVAL: Final = 120
MAX_SCAN_INTERVAL: Final = 86400

# Options: user-chosen recipe names ({"1": "Hausmischung", ...}); the grinder stores none
CONF_RECIPE_NAMES: Final = "recipe_names"
RECIPE_SLOTS: Final = range(1, 7)  # the E64 WS has six recipe slots

CONF_SAFETY_INTERVAL: Final = "safety_interval"
DEFAULT_SAFETY_INTERVAL: Final = 6  # h, catch-up download in trigger modes
MIN_SAFETY_INTERVAL: Final = 1
MAX_SAFETY_INTERVAL: Final = 48

# Download scheduling after a trigger (seconds after the trigger).
# Grind data is written right after grinding; the Sync Scale shot reaches the
# grinder later via the Mahlkönig cloud, hence the follow-up downloads.
POWER_FOLLOW_UPS: Final = (30, 300, 900)
MOTION_FOLLOW_UPS: Final = (120, 420, 1200)

# Never download more often than this, whatever triggers fire.
MIN_DOWNLOAD_SPACING: Final = timedelta(seconds=60)

# Refresh serial/model/firmware from the service page this often.
DEVICE_INFO_REFRESH: Final = timedelta(hours=24)

# Database schema versions this integration was tested with (settings.Version)
KNOWN_SCHEMA_VERSIONS: Final = frozenset({31})

# Hard limit for the database download (protects Home Assistant's memory)
MAX_DOWNLOAD_BYTES: Final = 20 * 1024 * 1024

# Repair issue ids
ISSUE_CERT_CHANGED: Final = "certificate_changed"
ISSUE_SCHEMA_UNKNOWN: Final = "schema_unknown"
ISSUE_SCHEMA_INCOMPATIBLE: Final = "schema_incompatible"
