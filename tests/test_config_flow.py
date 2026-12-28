"""Tests for the config flow."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bosch_homecomfort.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import GATEWAY_ID, FakeApi


async def _start(hass: HomeAssistant, key: str = " new-key "):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": key}
    )


async def test_single_gateway(hass: HomeAssistant, api: FakeApi) -> None:
    """The only gateway is set up without asking."""
    result = await _start(hass)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bosch Home Comfort K30"
    assert result["data"] == {
        "api_key": "new-key",
        "gateway_id": GATEWAY_ID,
        "gateway_type": "k30",
    }
    assert result["result"].unique_id == GATEWAY_ID


async def test_several_gateways(hass: HomeAssistant, api: FakeApi) -> None:
    """With several supported gateways the user chooses one."""
    api.gateways += [
        {"gatewayId": "2", "gatewayType": "k40"},
        {"gatewayId": "3", "gatewayType": "rac"},
    ]
    result = await _start(hass)
    assert result["step_id"] == "gateway"
    options = result["data_schema"].schema["gateway_id"].config["options"]
    assert [option["value"] for option in options] == [GATEWAY_ID, "2"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"gateway_id": "2"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["gateway_id"] == "2"


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, "invalid_auth"),
        (403, "invalid_auth"),
        (429, "rate_limit"),
        (500, "cannot_connect"),
        (302, "cannot_connect"),
    ],
)
async def test_errors(
    hass: HomeAssistant, api: FakeApi, status: int, error: str
) -> None:
    """Errors are shown and the user can try again."""
    api.status = status
    result = await _start(hass)
    assert result["errors"] == {"base": error}
    api.status = 200
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_no_supported_gateway(hass: HomeAssistant, api: FakeApi) -> None:
    """An account without a K30 or K40 gateway is explained."""
    api.gateways = [{"gatewayId": "3", "gatewayType": "rac"}]
    result = await _start(hass)
    assert result["errors"] == {"base": "no_gateway"}
    api.gateways = []
    result = await _start(hass)
    assert result["errors"] == {"base": "no_gateway"}


async def test_already_configured(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry
) -> None:
    """A gateway can only be set up once."""
    entry.add_to_hass(hass)
    result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize("kind", ["reauth", "reconfigure"])
async def test_replace_key(
    hass: HomeAssistant, api: FakeApi, entry: MockConfigEntry, kind: str
) -> None:
    """The key can be replaced, but not by one of another account."""
    entry.add_to_hass(hass)
    if kind == "reauth":
        result = await entry.start_reauth_flow(hass)
    else:
        result = await entry.start_reconfigure_flow(hass)

    own_gateways, api.gateways = (
        api.gateways,
        [{"gatewayId": "2", "gatewayType": "k30"}],
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": "other"}
    )
    assert result["errors"] == {"base": "wrong_account"}
    assert entry.data["api_key"] == "test-key"

    api.gateways = own_gateways
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == f"{kind}_successful"
    assert entry.data["api_key"] == "new-key"
    assert entry.data["gateway_id"] == GATEWAY_ID
