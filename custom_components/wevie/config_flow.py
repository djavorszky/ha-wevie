"""Setup screen: paste a key from wevie's Settings > Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
import voluptuous as vol

from .api import (
    WevieAuthError,
    WevieClient,
    WevieConnectionError,
    WeviePlanError,
    WevieResponseError,
    extract_key,
    normalize_url,
)
from .const import DEFAULT_URL, DOMAIN

KEY_FIELD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
URL_FIELD = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))


class WevieConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _check(self, user_input: dict[str, Any], errors: dict[str, str]) -> tuple[str, str] | None:
        """The address and key when wevie accepts them; otherwise fills errors."""
        key = extract_key(user_input[CONF_API_KEY])
        try:
            url = normalize_url(user_input.get(CONF_URL, DEFAULT_URL))
        except ValueError:
            errors[CONF_URL] = "invalid_url"
            return None
        if key is None:
            errors[CONF_API_KEY] = "invalid_key"
            return None
        try:
            await WevieClient(async_get_clientsession(self.hass), url, key).summary()
        except WevieAuthError:
            errors[CONF_API_KEY] = "invalid_auth"
        except WeviePlanError:
            errors["base"] = "needs_plus"
        except WevieConnectionError:
            errors["base"] = "cannot_connect"
        except WevieResponseError:
            errors["base"] = "bad_response"
        else:
            return url, key
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            checked = await self._check(user_input, errors)
            if checked:
                url, key = checked
                self._async_abort_entries_match({CONF_API_KEY: key})
                return self.async_create_entry(title="wevie", data={CONF_URL: url, CONF_API_KEY: key})
        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): KEY_FIELD,
                vol.Required(CONF_URL, default=DEFAULT_URL): URL_FIELD,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input) if user_input else schema,
            errors=errors,
            description_placeholders={"settings_url": f"{DEFAULT_URL}/settings/home-assistant"},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """wevie stopped accepting the key (revoked, or the plan ended): paste a new one."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            checked = await self._check({CONF_URL: entry.data[CONF_URL], **user_input}, errors)
            if checked:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: checked[1]})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): KEY_FIELD}),
            errors=errors,
            description_placeholders={"settings_url": f"{entry.data[CONF_URL]}/settings/home-assistant"},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            checked = await self._check(user_input, errors)
            if checked:
                url, key = checked
                return self.async_update_reload_and_abort(entry, data_updates={CONF_URL: url, CONF_API_KEY: key})
        schema = vol.Schema({vol.Required(CONF_API_KEY): KEY_FIELD, vol.Required(CONF_URL): URL_FIELD})
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(schema, {CONF_URL: entry.data[CONF_URL]}),
            errors=errors,
        )
