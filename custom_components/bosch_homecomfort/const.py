"""Constants for the Bosch Home Comfort integration."""

from datetime import timedelta

DOMAIN = "bosch_homecomfort"

CONF_GATEWAY_ID = "gateway_id"
CONF_GATEWAY_TYPE = "gateway_type"

API_KEYS_URL = "https://developer.bosch-homecomfortgroup.com/console/api-keys/"

# Gateway types the Open Web API supports.
SUPPORTED_GATEWAY_TYPES = ("k30", "k40")

OPERATING_INTERVAL = timedelta(minutes=5)
COUNTER_INTERVAL = timedelta(hours=1)

# The API allows 1000 requests per gateway and day. Operating values may use
# this many of them; the rest is left for counters, restarts and other clients.
OPERATING_DAILY_BUDGET = 880
