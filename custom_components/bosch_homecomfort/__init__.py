"""The Bosch Home Comfort integration."""

from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BoschApiError, BoschAuthError, BoschHomeComfortClient
from .binary_sensor import BINARY_SENSORS
from .const import (
    CONF_GATEWAY_ID,
    COUNTER_INTERVAL,
    DOMAIN,
    OPERATING_DAILY_BUDGET,
    OPERATING_INTERVAL,
)
from .coordinator import (
    BoschConfigEntry,
    BoschCoordinator,
    BoschData,
    async_read_installation,
)
from .entity import main_device_info, resource_paths
from .sensor import SENSORS

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: BoschConfigEntry) -> bool:
    """Set up a gateway from a config entry."""
    client = BoschHomeComfortClient(
        async_get_clientsession(hass), entry.data[CONF_API_KEY]
    )
    try:
        installation = await async_read_installation(
            client, entry.data[CONF_GATEWAY_ID]
        )
    except BoschAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except BoschApiError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        ) from err

    descriptions = (*SENSORS, *BINARY_SENSORS)
    operating = BoschCoordinator(
        hass,
        entry,
        client,
        "operating values",
        resource_paths(descriptions, installation, counters=False),
        OPERATING_INTERVAL,
        OPERATING_DAILY_BUDGET,
    )
    counters = BoschCoordinator(
        hass,
        entry,
        client,
        "counters",
        resource_paths(descriptions, installation, counters=True),
        COUNTER_INTERVAL,
    )
    await operating.async_config_entry_first_refresh()
    await counters.async_config_entry_first_refresh()

    # The devices of the circuits refer to this one, so it has to exist first.
    device = dr.async_get(hass).async_get_or_create_from_info(
        config_entry_id=entry.entry_id, device_info=main_device_info(installation)
    )
    entry.runtime_data = BoschData(installation, device.id, operating, counters)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BoschConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
