"""Constants for the wevie integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "wevie"

# wevie itself; the setup screen lets a person point at another one, such as a preview.
DEFAULT_URL: Final = "https://wevie.jdan.app"
API_PATH: Final = "/api/home-assistant"

# Entries change a few times a day.
SCAN_INTERVAL: Final = timedelta(minutes=5)
