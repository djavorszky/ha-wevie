"""Shared fixtures: a wevie that answers with tests/fixtures/summary.json."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wevie.const import API_PATH, DEFAULT_URL, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "wevie_ha_" + "a1" * 32
SUMMARY_URL = f"{DEFAULT_URL}{API_PATH}"


def load_summary() -> dict[str, Any]:
    return json.loads((FIXTURES / "summary.json").read_text())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load custom_components/wevie in every test."""


@pytest.fixture
def summary() -> dict[str, Any]:
    return copy.deepcopy(load_summary())


@pytest.fixture
def wevie(aioclient_mock: AiohttpClientMocker, summary: dict[str, Any]) -> AiohttpClientMocker:
    aioclient_mock.get(SUMMARY_URL, json=summary)
    return aioclient_mock


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="wevie", data={CONF_URL: DEFAULT_URL, CONF_API_KEY: KEY})
    entry.add_to_hass(hass)
    return entry


async def set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
