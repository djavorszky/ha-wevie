"""The client and the parser: errors map to the right kind, and the summary is read strictly."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.wevie.api import (
    WevieAuthError,
    WevieClient,
    WevieConnectionError,
    WeviePlanError,
    WevieResponseError,
    extract_key,
    normalize_url,
    parse_summary,
)
from custom_components.wevie.const import DEFAULT_URL

from .conftest import KEY, SUMMARY_URL


def test_parses_the_fixture(summary: dict[str, Any]) -> None:
    parsed = parse_summary(summary)
    niro = parsed.vehicles["12"]
    assert parsed.currency == "HUF"
    assert parsed.updated_at == datetime(2026, 12, 22, 10, tzinfo=UTC)
    assert niro.charging is True
    assert niro.last_charge is not None and niro.last_charge.energy_kwh == 30.5
    assert niro.maintenance.due_on == date(2027, 1, 14)
    assert parsed.vehicles["20"].last_charge is None


def test_ignores_fields_wevie_adds_later(summary: dict[str, Any]) -> None:
    summary["newTopLevel"] = 1
    summary["vehicles"]["12"]["batteryKwh"] = 64
    summary["vehicles"]["12"]["month"]["distance"] = 900
    assert parse_summary(summary).vehicles["12"].name == "Niro"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda s: s.pop("currency"), "currency is missing"),
        (lambda s: s["vehicles"]["12"].pop("charging"), "vehicles.12.charging is missing"),
        (lambda s: s["vehicles"]["12"].update(charging="yes"), "vehicles.12.charging is not true or false"),
        (lambda s: s["vehicles"]["12"].update(odometer="18250"), "vehicles.12.odometer is not a number"),
        (lambda s: s["vehicles"]["12"].update(odometerUnit="furlong"), "vehicles.12.odometerUnit is not one of"),
        (lambda s: s["vehicles"]["12"]["month"].update(charges=1.5), "vehicles.12.month.charges is not a whole"),
        (lambda s: s["vehicles"]["12"]["month"].update(totalCost=None), "vehicles.12.month.totalCost is null"),
        (lambda s: s["vehicles"]["12"]["maintenance"].update(status="overdue"), "maintenance.status is not one of"),
        (lambda s: s["vehicles"]["12"]["maintenance"].update(dueOn="14/01/2027"), "maintenance.dueOn is not a date"),
        (lambda s: s["vehicles"]["12"]["lastCharge"].update(endedAt="yesterday"), "lastCharge.endedAt is not a time"),
        (lambda s: s["vehicles"]["12"]["lastCharge"].update(endedAt="2026-12-20T06:00:00"), "with a zone"),
        (lambda s: s["vehicles"]["12"].update(id=13), "vehicles.12 has id 13"),
        (lambda s: s.update(vehicles=[]), "vehicles is not an object"),
    ],
)
def test_rejects_shapes_it_does_not_understand(summary: dict[str, Any], change: Any, message: str) -> None:
    change(summary)
    with pytest.raises(WevieResponseError, match=message):
        parse_summary(summary)


@pytest.mark.parametrize(
    "pasted",
    [KEY, f"Bearer {KEY}", f'wevie_home_assistant: "Bearer {KEY}"', f"  {KEY}\n"],
)
def test_extracts_the_key_from_what_was_pasted(pasted: str) -> None:
    assert extract_key(pasted) == KEY


@pytest.mark.parametrize("pasted", ["", "wevie_ha_short", "a1" * 32, "WEVIE_HA_" + "A1" * 32])
def test_finds_no_key(pasted: str) -> None:
    assert extract_key(pasted) is None


@pytest.mark.parametrize(
    ("url", "normal"),
    [
        (DEFAULT_URL, DEFAULT_URL),
        (f"{DEFAULT_URL}/", DEFAULT_URL),
        (f"{DEFAULT_URL}/api/home-assistant", DEFAULT_URL),
        (" http://localhost:8787 ", "http://localhost:8787"),
    ],
)
def test_normalizes_the_address(url: str, normal: str) -> None:
    assert normalize_url(url) == normal


@pytest.mark.parametrize("url", ["", "wevie.jdan.app", "ftp://wevie.jdan.app", "https://"])
def test_refuses_an_address(url: str) -> None:
    with pytest.raises(ValueError):
        normalize_url(url)


async def test_sends_the_key(hass: HomeAssistant, wevie: AiohttpClientMocker) -> None:
    await WevieClient(async_get_clientsession(hass), DEFAULT_URL, KEY).summary()
    assert wevie.mock_calls[0][3]["Authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"status": 401}, WevieAuthError),
        ({"status": 403}, WeviePlanError),
        ({"status": 429}, WevieConnectionError),
        ({"status": 502}, WevieConnectionError),
        ({"status": 404}, WevieResponseError),
        ({"text": "<html>maintenance</html>"}, WevieResponseError),
        ({"exc": aiohttp.ClientConnectionError()}, WevieConnectionError),
        ({"exc": TimeoutError()}, WevieConnectionError),
    ],
)
async def test_maps_failures(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: dict, error: type
) -> None:
    aioclient_mock.get(SUMMARY_URL, **answer)
    with pytest.raises(error):
        await WevieClient(async_get_clientsession(hass), DEFAULT_URL, KEY).summary()
