"""The setup screen, and the screens for a new key and a changed address."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wevie.const import DEFAULT_URL, DOMAIN

from .conftest import KEY, SUMMARY_URL, set_up

PREVIEW = "https://wevie-preview.jdan.app"


async def test_sets_up_with_a_pasted_secrets_line(hass: HomeAssistant, wevie: AiohttpClientMocker) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: f'wevie_home_assistant: "Bearer {KEY}"', CONF_URL: f"{DEFAULT_URL}/"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "wevie"
    assert result["data"] == {CONF_URL: DEFAULT_URL, CONF_API_KEY: KEY}


@pytest.mark.parametrize(
    ("answer", "field", "error"),
    [
        ({"status": 401}, CONF_API_KEY, "invalid_auth"),
        ({"status": 403}, "base", "needs_plus"),
        ({"status": 503}, "base", "cannot_connect"),
        ({"json": {"vehicles": {}}}, "base", "bad_response"),
    ],
)
async def test_explains_what_went_wrong_and_recovers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, summary: dict, answer: dict, field: str, error: str
) -> None:
    aioclient_mock.get(SUMMARY_URL, **answer)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: KEY, CONF_URL: DEFAULT_URL}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {field: error}

    aioclient_mock.clear_requests()
    aioclient_mock.get(SUMMARY_URL, json=summary)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: KEY, CONF_URL: DEFAULT_URL}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("data", "field", "error"),
    [
        ({CONF_API_KEY: "not a key", CONF_URL: DEFAULT_URL}, CONF_API_KEY, "invalid_key"),
        ({CONF_API_KEY: KEY, CONF_URL: "wevie.jdan.app"}, CONF_URL, "invalid_url"),
    ],
)
async def test_checks_the_fields_before_calling_wevie(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, data: dict, field: str, error: str
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {field: error}
    assert aioclient_mock.call_count == 0


async def test_refuses_the_same_key_twice(
    hass: HomeAssistant, wevie: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: KEY, CONF_URL: DEFAULT_URL}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_takes_a_new_key_after_the_old_one_was_revoked(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, summary: dict, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(SUMMARY_URL, status=401)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]

    new_key = "wevie_ha_" + "b2" * 32
    aioclient_mock.clear_requests()
    aioclient_mock.get(SUMMARY_URL, json=summary)
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {CONF_API_KEY: new_key})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == new_key
    assert entry.data[CONF_URL] == DEFAULT_URL


async def test_reconfigures_the_address(
    hass: HomeAssistant, wevie: AiohttpClientMocker, summary: dict, entry: MockConfigEntry
) -> None:
    await set_up(hass, entry)
    wevie.get(f"{PREVIEW}/api/home-assistant", json=summary)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: KEY, CONF_URL: PREVIEW})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_URL] == PREVIEW
