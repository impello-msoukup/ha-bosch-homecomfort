"""Constants for the Bosch Home Comfort integration."""

from datetime import timedelta

DOMAIN = "bosch_homecomfort"

CONF_GATEWAY_ID = "gateway_id"
CONF_GATEWAY_TYPE = "gateway_type"

API_KEYS_URL = "https://developer.bosch-homecomfortgroup.com/console/api-keys/"

# Gateway types the Open Web API supports.
SUPPORTED_GATEWAY_TYPES = ("k30", "k40")

OPERATING_INTERVAL = timedelta(minutes=5)
# Home Assistant closes its statistics every hour, so the counters are read
# shortly before that, and once more halfway through.
COUNTER_MINUTES = (25, 55)
# A failed reading is repeated, so that it still makes it before the full hour.
COUNTER_RETRIES = 2
COUNTER_RETRY_INTERVAL = timedelta(minutes=1)

# The API allows 1000 requests per gateway and day. Operating values may use
# this many of them; the rest is left for counters, restarts and other clients.
OPERATING_DAILY_BUDGET = 880
