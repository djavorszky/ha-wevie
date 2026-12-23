"""Diagnostics never contain the key."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from .conftest import KEY, set_up


async def test_diagnostics_leave_out_the_key(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, wevie: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    await set_up(hass, entry)
    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert KEY not in str(diagnostics)
    assert diagnostics["summary"]["vehicles"]["12"]["name"] == "Niro"
