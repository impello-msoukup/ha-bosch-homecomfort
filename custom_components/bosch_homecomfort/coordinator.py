"""Data update coordinators for the Bosch Home Comfort integration."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from http import HTTPStatus
import logging
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    BoschApiError,
    BoschAuthError,
    BoschHomeComfortClient,
    BoschRateLimitError,
    Resource,
    batch_count,
)
from .const import (
    CONF_GATEWAY_ID,
    COUNTER_MINUTES,
    COUNTER_RETRIES,
    COUNTER_RETRY_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

_SECONDS_PER_DAY = 86400
# Codes that say the resource is not there, as opposed to a temporary problem.
_NOT_AVAILABLE = {
    HTTPStatus.BAD_REQUEST,
    HTTPStatus.FORBIDDEN,
    HTTPStatus.NOT_FOUND,
}

type BoschConfigEntry = ConfigEntry[BoschData]


@dataclass(frozen=True, slots=True)
class Installation:
    """What is connected to the gateway. Read once, when the entry is set up."""

    gateway_id: str
    is_heat_pump: bool
    manufacturer: str
    model: str
    firmware: str | None
    heating_circuits: tuple[str, ...]
    dhw_circuits: tuple[str, ...]


@dataclass(slots=True)
class BoschData:
    """Runtime data of a config entry."""

    installation: Installation
    device_id: str
    operating: BoschCoordinator
    counters: BoschCounterCoordinator


class BoschCoordinator(DataUpdateCoordinator[dict[str, Resource]]):
    """Read a group of resources at a common interval."""

    config_entry: BoschConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: BoschConfigEntry,
        client: BoschHomeComfortClient,
        name: str,
        paths: Iterable[str],
        interval: timedelta,
        daily_budget: int | None = None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {name}",
            update_interval=interval,
        )
        self._client = client
        self._gateway_id: str = entry.data[CONF_GATEWAY_ID]
        self._base_interval = interval
        self._daily_budget = daily_budget
        self._discovered = False
        self.supported: list[str] = list(dict.fromkeys(paths))

    @override
    async def _async_update_data(self) -> dict[str, Resource]:
        """Read the resources that enabled entities need."""
        paths = self.supported
        if self._discovered:
            wanted = set(self.async_contexts())
            paths = [path for path in paths if path in wanted] or paths
        if not paths:
            return {}

        try:
            result = await self._client.async_read(self._gateway_id, paths)
        except BoschAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except BoschRateLimitError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="rate_limit",
                retry_after=err.retry_after,
            ) from err
        except BoschApiError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        missing = {
            path for path, code in result.errors.items() if code in _NOT_AVAILABLE
        }
        if not result.resources and missing != set(paths):
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="gateway_offline"
            )

        if self._discovered:
            # Reading an invalid path again would cost extra requests every time.
            missing = {
                path
                for path in missing
                if result.errors[path] == HTTPStatus.BAD_REQUEST
            }
        if missing:
            _LOGGER.debug("Not available on this system: %s", sorted(missing))
            self.supported = [path for path in self.supported if path not in missing]
        self._discovered = True
        self._adapt_interval(len([path for path in paths if path not in missing]))
        return result.resources

    def _adapt_interval(self, resources: int) -> None:
        """Slow down when there is more to read than the daily limit allows."""
        if self._daily_budget is None:
            return
        seconds = batch_count(resources) * _SECONDS_PER_DAY / self._daily_budget
        self.update_interval = max(self._base_interval, timedelta(seconds=seconds))


class BoschCounterCoordinator(BoschCoordinator):
    """Read the counters at fixed minutes of every hour."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: BoschConfigEntry,
        client: BoschHomeComfortClient,
        paths: Iterable[str],
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass, entry, client, "counters", paths, _until_next_counter_read()
        )
        self._retries = 0

    @override
    async def _async_update_data(self) -> dict[str, Resource]:
        """Read the counters and aim for the next fixed time."""
        retry = False
        try:
            return await super()._async_update_data()
        except UpdateFailed as err:
            # After a rate limit the API says itself when to come back.
            retry = err.retry_after is None and self._retries < COUNTER_RETRIES
            raise
        finally:
            self._retries = self._retries + 1 if retry else 0
            self.update_interval = (
                COUNTER_RETRY_INTERVAL if retry else _until_next_counter_read()
            )


def _until_next_counter_read() -> timedelta:
    """Return the time left until the counters are due.

    Statistics are cut at full hours of UTC, so that is the clock that counts.
    """
    now = dt_util.utcnow()
    # The coordinator can fire up to a second early. Without the extra second it
    # would then read twice.
    hour = now.replace(minute=0, second=1, microsecond=0)
    minutes = (*COUNTER_MINUTES, COUNTER_MINUTES[0] + 60)
    return next(
        due - now
        for due in (hour + timedelta(minutes=minute) for minute in minutes)
        if due - now > timedelta(seconds=1)
    )


async def async_read_installation(
    client: BoschHomeComfortClient, gateway_id: str
) -> Installation:
    """Find out what is connected to the gateway."""
    result = await client.async_read(
        gateway_id,
        (
            "/heatingCircuits",
            "/dhwCircuits",
            "/system/type",
            "/gateway/brand",
            "/gateway/versionHardware",
            "/gateway/versionFirmware",
        ),
    )

    def text(path: str) -> str | None:
        value = result.resources.get(path, {}).get("value")
        return str(value) if value else None

    def circuits(path: str) -> tuple[str, ...]:
        if path not in result.resources:
            if result.errors.get(path) in _NOT_AVAILABLE:
                return ()
            raise BoschApiError("Gateway did not list its circuits")
        prefix = f"{path}/"
        return tuple(
            reference["id"].removeprefix(prefix)
            for reference in result.resources[path].get("references") or []
            if str(reference.get("id", "")).startswith(prefix)
        )

    return Installation(
        gateway_id=gateway_id,
        is_heat_pump=(text("/system/type") or "").startswith("heatpump"),
        manufacturer=text("/gateway/brand") or "Bosch",
        model=(text("/gateway/versionHardware") or "Gateway").split("_")[0],
        firmware=text("/gateway/versionFirmware"),
        heating_circuits=circuits("/heatingCircuits"),
        dhw_circuits=circuits("/dhwCircuits"),
    )
