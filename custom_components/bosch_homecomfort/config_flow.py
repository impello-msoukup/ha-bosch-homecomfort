"""Config flow for the Bosch Home Comfort integration."""

from collections.abc import Mapping
import logging
from typing import Any, override

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_API_KEY
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    BoschApiError,
    BoschAuthError,
    BoschHomeComfortClient,
    BoschRateLimitError,
    Gateway,
)
from .const import (
    API_KEYS_URL,
    CONF_GATEWAY_ID,
    CONF_GATEWAY_TYPE,
    DOMAIN,
    SUPPORTED_GATEWAY_TYPES,
)

_LOGGER = logging.getLogger(__name__)

KEY_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class BoschHomeComfortConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a gateway with an API key."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._api_key = ""
        self._gateways: list[Gateway] = []

    async def _async_check_key(self, api_key: str) -> dict[str, str]:
        """Load the gateways of the key and return the errors to show."""
        client = BoschHomeComfortClient(async_get_clientsession(self.hass), api_key)
        try:
            self._gateways = await client.async_get_gateways()
        except BoschAuthError:
            return {"base": "invalid_auth"}
        except BoschRateLimitError:
            return {"base": "rate_limit"}
        except BoschApiError:
            return {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error")
            return {"base": "unknown"}
        self._api_key = api_key
        return {}

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the API key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_check_key(user_input[CONF_API_KEY].strip())
            if not errors:
                supported = [
                    gateway
                    for gateway in self._gateways
                    if gateway.gateway_type in SUPPORTED_GATEWAY_TYPES
                ]
                configured = self._async_current_ids()
                self._gateways = [
                    gateway
                    for gateway in supported
                    if gateway.gateway_id not in configured
                ]
                if supported and not self._gateways:
                    return self.async_abort(reason="already_configured")
                if len(self._gateways) == 1:
                    return await self._async_create(self._gateways[0])
                if self._gateways:
                    return await self.async_step_gateway()
                errors = {"base": "no_gateway"}
        return self._show_key_form("user", errors)

    async def async_step_gateway(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose one of several gateways."""
        if user_input is not None:
            for gateway in self._gateways:
                if gateway.gateway_id == user_input[CONF_GATEWAY_ID]:
                    return await self._async_create(gateway)
        options = [
            SelectOptionDict(
                value=gateway.gateway_id,
                label=f"{gateway.gateway_type.upper()} ({gateway.gateway_id})",
            )
            for gateway in self._gateways
        ]
        return self.async_show_form(
            step_id="gateway",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_GATEWAY_ID): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def _async_create(self, gateway: Gateway) -> ConfigFlowResult:
        await self.async_set_unique_id(gateway.gateway_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"Bosch Home Comfort {gateway.gateway_type.upper()}",
            data={
                CONF_API_KEY: self._api_key,
                CONF_GATEWAY_ID: gateway.gateway_id,
                CONF_GATEWAY_TYPE: gateway.gateway_type,
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start when the API refuses the key, for example once it expires."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new API key."""
        return await self._async_replace_key(
            "reauth_confirm", self._get_reauth_entry(), user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user replace the API key at any time."""
        return await self._async_replace_key(
            "reconfigure", self._get_reconfigure_entry(), user_input
        )

    async def _async_replace_key(
        self, step_id: str, entry: ConfigEntry, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_check_key(user_input[CONF_API_KEY].strip())
            if not errors:
                gateway_id = entry.data[CONF_GATEWAY_ID]
                if any(item.gateway_id == gateway_id for item in self._gateways):
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_API_KEY: self._api_key}
                    )
                errors = {"base": "wrong_account"}
        return self._show_key_form(step_id, errors)

    def _show_key_form(self, step_id: str, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step_id,
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"api_keys_url": API_KEYS_URL},
        )
