"""Fixtures: a simulated API that answers like a K30RF with a heat pump."""

from collections.abc import Generator
import json
from pathlib import Path
import re
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.bosch_homecomfort.const import DOMAIN

GATEWAY_ID = "123456789"
API_KEY = "test-key"


class FakeApi:
    """The parts of the Open Web API the integration uses."""

    def __init__(self) -> None:
        """Load the answers of a real gateway."""
        path = Path(__file__).parent / "fixtures" / "k30_heat_pump.json"
        fixture = json.loads(path.read_text(encoding="utf-8"))
        self.resources: dict[str, Any] = fixture["resources"]
        self.errors: dict[str, int] = fixture["errors"]
        self.gateways = [{"gatewayId": GATEWAY_ID, "gatewayType": "k30"}]
        self.valid_key = API_KEY
        self.status = 200
        self.headers: dict[str, str] = {}
        self.queries: list[list[str]] = []

    async def __call__(
        self, method: str, url: URL, data: Any
    ) -> AiohttpClientMockResponse:
        """Answer a request."""

        def answer(status: int, body: Any = None) -> AiohttpClientMockResponse:
            return AiohttpClientMockResponse(
                method, url, status=status, json=body or {}, headers=self.headers
            )

        if self.status != 200:
            return answer(self.status)
        if url.path == "/gateways":
            return answer(200, {"data": self.gateways})

        paths = list(url.query.values())
        assert 1 <= len(paths) <= 10
        self.queries.append(paths)
        if any(self.errors.get(path) == 400 for path in paths):
            return answer(400)
        # Answers can come in any order.
        return answer(
            200,
            {
                "references": [
                    self.resources.get(path)
                    or {
                        "id": path,
                        "type": "statusCode",
                        "value": self.errors.get(path, 404),
                    }
                    for path in reversed(paths)
                ]
            },
        )


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration."""


@pytest.fixture(autouse=True)
def _no_pacing() -> Generator[None]:
    """Do not wait between requests."""
    with patch("custom_components.bosch_homecomfort.api.SECONDS_PER_RESOURCE", 0):
        yield


@pytest.fixture
def api(aioclient_mock: AiohttpClientMocker) -> FakeApi:
    """Return the simulated API."""
    fake = FakeApi()
    aioclient_mock.get(
        re.compile(r"^https://api\.bosch-homecomfortgroup\.com/.*"), side_effect=fake
    )
    return fake


@pytest.fixture
def entry() -> MockConfigEntry:
    """Return a config entry for the simulated gateway."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Bosch Home Comfort K30",
        unique_id=GATEWAY_ID,
        data={
            "api_key": API_KEY,
            "gateway_id": GATEWAY_ID,
            "gateway_type": "k30",
        },
    )
