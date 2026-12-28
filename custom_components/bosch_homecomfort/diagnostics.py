"""Diagnostics for the Bosch Home Comfort integration."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from .const import CONF_GATEWAY_ID
from .coordinator import BoschConfigEntry, BoschCoordinator

TO_REDACT = {CONF_API_KEY, CONF_GATEWAY_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BoschConfigEntry
) -> dict[str, Any]:
    """Return diagnostics without the API key and gateway ID."""
    data = entry.runtime_data
    return async_redact_data(
        {
            "entry": dict(entry.data),
            "installation": asdict(data.installation),
            "operating": _coordinator(data.operating),
            "counters": _coordinator(data.counters),
        },
        TO_REDACT,
    )


def _coordinator(coordinator: BoschCoordinator) -> dict[str, Any]:
    return {
        "last_update_success": coordinator.last_update_success,
        "update_interval": str(coordinator.update_interval),
        "supported": coordinator.supported,
        "data": coordinator.data,
    }
