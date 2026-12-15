"""Constants for the Mahlkönig E64 WS (local) integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "mahlkoenig_e64_local"
MANUFACTURER: Final = "Mahlkönig"

# Config entry data
CONF_MAC: Final = "mac"

# Plausibility filter for shots in the long-term statistics. The scale marks
# virtually every shot as valid, also aborted ones (e.g. 1.4 g in 5 s).
CONF_MIN_OUT: Final = "min_out_g"
CONF_MIN_SHOT_TIME: Final = "min_shot_time_s"
CONF_MAX_OUT_PERCENT: Final = "max_out_percent"
DEFAULT_MIN_OUT: Final = 15
DEFAULT_MIN_SHOT_TIME: Final = 10
DEFAULT_MAX_OUT_PERCENT: Final = 200
CONF_CERT_FINGERPRINT: Final = "cert_fingerprint"

# Options: how downloads are triggered
CONF_TRIGGER_MODE: Final = "trigger_mode"
TRIGGER_POWER: Final = "power"  # power plug on the grinder
TRIGGER_MACHINE: Final = "machine"  # power plug on the espresso machine
TRIGGER_MOTION: Final = "motion"
TRIGGER_INTERVAL: Final = "interval"
TRIGGER_MODES: Final = (TRIGGER_POWER, TRIGGER_MACHINE, TRIGGER_MOTION, TRIGGER_INTERVAL)

CONF_POWER_ENTITY: Final = "power_entity"
CONF_POWER_THRESHOLD: Final = "power_threshold"
DEFAULT_POWER_THRESHOLD: Final = 50  # W; standby is a few W, the motor several 100 W

# Minimum time the power must stay above the threshold without interruption.
CONF_MIN_DURATION: Final = "min_duration"
DEFAULT_MIN_DURATION: Final = 0  # grinder plug: every rise is a grind
# Espresso machine: keep-warm pulses last 10-30 s, reheating after a shot 45 s to 4 min
# (values from a tested setup, see detector.py)
DEFAULT_MACHINE_THRESHOLD: Final = 100
DEFAULT_MACHINE_MIN_DURATION: Final = 40

# Optional condition: only react while this entity is on (e.g. presence in the
# kitchen, or the espresso machine's switch). "Recently on" counts too.
CONF_CONDITION_ENTITY: Final = "condition_entity"
CONDITION_GRACE: Final = timedelta(minutes=5)

CONF_MOTION_ENTITY: Final = "motion_entity"

CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_SCAN_INTERVAL: Final = 900  # s, interval mode
MIN_SCAN_INTERVAL: Final = 120
MAX_SCAN_INTERVAL: Final = 86400

# Options: user-chosen names per recipe segment ({"1:8": "Hausmischung", ...});
# the grinder stores no names. See parser.RecipeSegment.
CONF_SEGMENT_NAMES: Final = "segment_names"
# Segments the user has already been told about (no repair issue for these)
CONF_KNOWN_SEGMENTS: Final = "known_segments"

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
ISSUE_RECIPE_CHANGED: Final = "recipe_changed"

# Optional Mahlkönig Sync cloud (read-only, see cloud.py). Credentials live in
# the config entry data like the grinder's owner password.
CONF_CLOUD_USERNAME: Final = "cloud_username"
CONF_CLOUD_PASSWORD: Final = "cloud_password"  # noqa: S105 - config key, not a secret
# Recipes change rarely; a slow poll keeps the load on the cloud low.
CLOUD_SCAN_INTERVAL: Final = timedelta(minutes=30)
ISSUE_CLOUD_AUTH: Final = "cloud_auth_failed"

# Optional Grind-by-Sync with a scale in Home Assistant: the integration plays
# the espresso machine the grinder polls (Xenia protocol, see xenia.py).
CONF_GBS_ENABLED: Final = "gbs_enabled"
CONF_GBS_WEIGHT_ENTITY: Final = "gbs_weight_entity"
CONF_GBS_TIMER_ENTITY: Final = "gbs_timer_entity"
CONF_GBS_PORT: Final = "gbs_port"
CONF_GBS_MACHINE_ENTITY: Final = "gbs_machine_entity"
DEFAULT_GBS_PORT: Final = 80
GBS_OPTION_KEYS: Final = (
    CONF_GBS_ENABLED,
    CONF_GBS_WEIGHT_ENTITY,
    CONF_GBS_TIMER_ENTITY,
    CONF_GBS_PORT,
    CONF_GBS_MACHINE_ENTITY,
)
ISSUE_GBS_PORT: Final = "gbs_port_in_use"
