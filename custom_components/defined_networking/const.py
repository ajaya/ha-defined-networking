"""Constants for the Defined Networking integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "defined_networking"
API_BASE: Final = "https://api.defined.net"

SCAN_INTERVAL: Final = timedelta(seconds=60)

CONF_STALE_MINUTES: Final = "stale_minutes"
DEFAULT_STALE_MINUTES: Final = 5
MIN_STALE_MINUTES: Final = 2
MAX_STALE_MINUTES: Final = 60

CONF_PROBE: Final = "probe"
DEFAULT_PROBE: Final = True

CONF_PROBE_INTERVAL: Final = "probe_interval"
DEFAULT_PROBE_INTERVAL: Final = 60
MIN_PROBE_INTERVAL: Final = 15
MAX_PROBE_INTERVAL: Final = 600

# List of network ids to include; an empty list means all networks.
CONF_NETWORKS: Final = "networks"
