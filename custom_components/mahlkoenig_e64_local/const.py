"""Constants for the Mahlkönig E64 WS (local) integration."""

from typing import Final

DOMAIN: Final = "mahlkoenig_e64_local"
MANUFACTURER: Final = "Mahlkönig"

CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 3600
