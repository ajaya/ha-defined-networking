"""Config, reauth, reconfigure and options flows for Defined Networking."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import (
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_KEY
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from . import DefinedConfigEntry
from .api import DefinedApiError, DefinedAuthError, DefinedClient
from .const import (
    CONF_NETWORKS,
    CONF_STALE_MINUTES,
    DEFAULT_STALE_MINUTES,
    DOMAIN,
    MAX_STALE_MINUTES,
    MIN_STALE_MINUTES,
)
from .models import Organization

_LOGGER = logging.getLogger(__name__)

API_KEY_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class DefinedNetworkingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for an API key and key the entry by its organization."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(entry: DefinedConfigEntry) -> DefinedOptionsFlow:
        """Return the options flow."""
        return DefinedOptionsFlow()

    async def _validate(
        self, user_input: dict[str, Any], errors: dict[str, str]
    ) -> Organization | None:
        """Return the key's organization, or None with errors filled in."""
        client = DefinedClient(
            async_get_clientsession(self.hass), user_input[CONF_API_KEY]
        )
        try:
            return await client.whoami()
        except DefinedAuthError:
            errors["base"] = "invalid_auth"
        except DefinedApiError:
            errors["base"] = "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected error validating the API key")
            errors["base"] = "unknown"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the first step: enter an API key."""
        errors: dict[str, str] = {}
        if user_input is not None and (org := await self._validate(user_input, errors)):
            await self.async_set_unique_id(org.id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=org.name, data={CONF_API_KEY: user_input[CONF_API_KEY]}
            )
        return self.async_show_form(
            step_id="user", data_schema=API_KEY_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauth when the stored key is rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key for the same organization."""
        errors: dict[str, str] = {}
        if user_input is not None and (org := await self._validate(user_input, errors)):
            await self.async_set_unique_id(org.id)
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(),
                data_updates={CONF_API_KEY: user_input[CONF_API_KEY]},
            )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=API_KEY_SCHEMA,
            errors=errors,
            description_placeholders={"name": self._get_reauth_entry().title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace the key with another one for the same organization."""
        errors: dict[str, str] = {}
        if user_input is not None and (org := await self._validate(user_input, errors)):
            await self.async_set_unique_id(org.id)
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(),
                data_updates={CONF_API_KEY: user_input[CONF_API_KEY]},
            )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=API_KEY_SCHEMA,
            errors=errors,
            description_placeholders={"name": self._get_reconfigure_entry().title},
        )


class DefinedOptionsFlow(OptionsFlowWithReload):
    """Choose the stale threshold and which networks to show."""

    config_entry: DefinedConfigEntry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and save the options; saving reloads the entry."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_STALE_MINUTES: int(user_input[CONF_STALE_MINUTES]),
                    CONF_NETWORKS: user_input.get(CONF_NETWORKS, []),
                }
            )

        options = self.config_entry.options
        offered = self._network_options(options.get(CONF_NETWORKS, []))
        offered_ids = {option["value"] for option in offered}
        # Pre-select only networks still offered; a gone one would fail validation.
        selected = [
            net_id for net_id in options.get(CONF_NETWORKS, []) if net_id in offered_ids
        ]
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_STALE_MINUTES,
                    default=options.get(CONF_STALE_MINUTES, DEFAULT_STALE_MINUTES),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_STALE_MINUTES,
                        max=MAX_STALE_MINUTES,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Optional(CONF_NETWORKS, default=selected): SelectSelector(
                    SelectSelectorConfig(options=offered, multiple=True)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    def _network_options(self, selected: list[str]) -> list[SelectOptionDict]:
        """Return the networks to offer; the saved ids if the entry is not loaded."""
        if self.config_entry.state is ConfigEntryState.LOADED:
            networks = self.config_entry.runtime_data.coordinator.data.networks
            return [
                SelectOptionDict(value=net.id, label=net.name)
                for net in networks.values()
            ]
        return [SelectOptionDict(value=net_id, label=net_id) for net_id in selected]
