"""Read-only client for the Bosch Home Comfort Open Web API."""

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field
from http import HTTPStatus
import logging
from time import monotonic
from typing import Any

import aiohttp
from yarl import URL

_LOGGER = logging.getLogger(__name__)

BASE_URL = URL("https://api.bosch-homecomfortgroup.com")
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=40)

# One query reads up to 10 resources and counts once towards the daily limit.
BATCH_SIZE = 10
# Every resource counts towards the burst limit of 10 per second.
SECONDS_PER_RESOURCE = 0.11
DEFAULT_RETRY_AFTER = 900

type Resource = dict[str, Any]


class BoschApiError(Exception):
    """The API could not be reached or returned an unexpected answer."""


class BoschAuthError(BoschApiError):
    """The API key is invalid, revoked or expired."""


class BoschUnsupportedGatewayError(BoschApiError):
    """The API does not support this type of gateway."""


class BoschRateLimitError(BoschApiError):
    """The request limit of the gateway is used up."""

    def __init__(self, retry_after: float) -> None:
        """Remember how long to wait."""
        super().__init__(f"Rate limit reached, retry after {retry_after:.0f} s")
        self.retry_after = retry_after


class _BadRequestError(BoschApiError):
    """The API rejected the request as invalid."""


@dataclass(frozen=True, slots=True)
class Gateway:
    """A gateway registered to the account."""

    gateway_id: str
    gateway_type: str


@dataclass(slots=True)
class ReadResult:
    """Resources that were read, and the status code of those that were not."""

    resources: dict[str, Resource] = field(default_factory=dict)
    errors: dict[str, int] = field(default_factory=dict)


def _batches(paths: list[str]) -> list[list[str]]:
    return [paths[i : i + BATCH_SIZE] for i in range(0, len(paths), BATCH_SIZE)]


def batch_count(resources: int) -> int:
    """Return how many requests are needed to read this many resources."""
    return -(-resources // BATCH_SIZE)


class BoschHomeComfortClient:
    """Read values from the Open Web API."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        """Initialize the client."""
        self._session = session
        self._api_key = api_key
        self._lock = asyncio.Lock()
        self._next_request = 0.0

    async def async_get_gateways(self) -> list[Gateway]:
        """Return the gateways the API key can access."""
        try:
            payload = await self._async_get(BASE_URL / "gateways", {}, 1)
            return [
                Gateway(str(item["gatewayId"]), str(item["gatewayType"]).lower())
                for item in payload["data"]
            ]
        except (KeyError, TypeError) as err:
            raise BoschApiError("Unexpected list of gateways") from err

    async def async_read(self, gateway_id: str, paths: Iterable[str]) -> ReadResult:
        """Read resources of a gateway in as few requests as possible."""
        result = ReadResult()
        for batch in _batches(list(dict.fromkeys(paths))):
            await self._async_read_batch(gateway_id, batch, result)
        return result

    async def _async_read_batch(
        self, gateway_id: str, paths: list[str], result: ReadResult
    ) -> None:
        url = BASE_URL / "gateways" / gateway_id / "gateway" / "query"
        params = {f"uri{index}": path for index, path in enumerate(paths, 1)}
        try:
            payload = await self._async_get(url, params, len(paths))
        except _BadRequestError:
            # A single path the API does not know makes the whole batch fail.
            if len(paths) == 1:
                result.errors[paths[0]] = HTTPStatus.BAD_REQUEST
                return
            middle = len(paths) // 2
            await self._async_read_batch(gateway_id, paths[:middle], result)
            await self._async_read_batch(gateway_id, paths[middle:], result)
            return

        references = payload.get("references")
        if not isinstance(references, list):
            raise BoschApiError("Unexpected answer to a query")
        for item in references:
            if not isinstance(item, dict) or (path := item.get("id")) not in paths:
                continue
            if item.get("type") == "statusCode":
                code = item.get("value")
                result.errors[path] = int(code) if isinstance(code, int | float) else 0
            else:
                result.resources[path] = item
        for path in paths:
            if path not in result.resources:
                result.errors.setdefault(path, 0)

    async def _async_get(
        self, url: URL, params: dict[str, str], cost: int
    ) -> dict[str, Any]:
        """Send a GET request, keeping to the burst limit."""
        async with self._lock:
            if (delay := self._next_request - monotonic()) > 0:
                await asyncio.sleep(delay)
            try:
                async with self._session.get(
                    url,
                    params=params,
                    headers={"x-api-key": self._api_key},
                    timeout=REQUEST_TIMEOUT,
                    # Never pass the API key on to another host.
                    allow_redirects=False,
                ) as response:
                    self._raise_for_status(response, url)
                    payload = await response.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise BoschApiError(f"Request failed: {type(err).__name__}") from err
            finally:
                self._next_request = monotonic() + cost * SECONDS_PER_RESOURCE
        if not isinstance(payload, dict):
            raise BoschApiError("Unexpected answer")
        return payload

    @staticmethod
    def _raise_for_status(response: aiohttp.ClientResponse, url: URL) -> None:
        status = response.status
        if status == HTTPStatus.OK:
            return
        _LOGGER.debug(
            "API returned %s, request id %s",
            status,
            response.headers.get("x-request-id"),
        )
        if status == HTTPStatus.UNAUTHORIZED or (
            status == HTTPStatus.FORBIDDEN and url.path == "/gateways"
        ):
            raise BoschAuthError("API key was refused")
        if status == HTTPStatus.TOO_MANY_REQUESTS:
            try:
                retry_after = float(response.headers["Retry-After"])
            except KeyError, ValueError:
                retry_after = DEFAULT_RETRY_AFTER
            raise BoschRateLimitError(max(retry_after, 1))
        if status == HTTPStatus.UNPROCESSABLE_ENTITY:
            raise BoschUnsupportedGatewayError("Gateway type is not supported")
        if status == HTTPStatus.BAD_REQUEST:
            raise _BadRequestError("Invalid request")
        raise BoschApiError(f"API returned status {status}")
