"""Battery according to charges: the start level while a charge runs, the end level after, and the start level of a
charge logged only once it was over."""

from __future__ import annotations

import copy
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from .conftest import set_up
from .test_init import answer, poll

BATTERY = "sensor.niro_battery_according_to_charges"


def idle(summary: dict[str, Any], **last_charge: Any) -> dict[str, Any]:
    """A copy with the Niro not charging, and last_charge's fields over the fixture's last charge."""
    summary = copy.deepcopy(summary)
    niro = summary["vehicles"]["12"]
    niro.update(charging=False, chargeStartedAt=None, chargeSocStart=None)
    niro["lastCharge"] = {**niro["lastCharge"], **last_charge}
    return summary


def track(hass: HomeAssistant) -> list[str]:
    states: list[str] = []

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        if event.data["new_state"] is not None:
            states.append(event.data["new_state"].state)

    async_track_state_change_event(hass, BATTERY, changed)
    return states


async def test_running_charge_shows_its_start(
    hass: HomeAssistant, wevie: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    await set_up(hass, entry)
    state = hass.states.get(BATTERY)
    assert state.state == "35"
    assert state.attributes["charging"] is True
    assert state.attributes["battery_at_start"] == 35
    assert state.attributes["battery_at_end"] is None
    assert state.attributes["started_at"] == "2026-12-22T08:15:00+00:00"
    # A plug-in hybrid without battery levels.
    assert hass.states.get("sensor.outlander_battery_according_to_charges").state == "unknown"


async def test_finished_charge_steps_from_start_to_end(
    hass: HomeAssistant,
    wevie: AiohttpClientMocker,
    entry: MockConfigEntry,
    summary: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await set_up(hass, entry)
    states = track(hass)
    finished = idle(
        summary, startedAt="2026-12-22T08:15:00.000Z", endedAt="2026-12-22T10:00:00.000Z", socStart=35, socEnd=90
    )
    await answer(wevie, json=finished)
    await poll(hass, freezer)
    # The start was shown while it ran, so the end follows it directly.
    assert states == ["90"]
    attributes = hass.states.get(BATTERY).attributes
    assert (attributes["battery_at_start"], attributes["battery_at_end"]) == (35, 90)
    assert attributes["ended_at"] == "2026-12-22T10:00:00+00:00"


async def test_charge_logged_afterwards_shows_its_start_first(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    summary: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await answer(aioclient_mock, json=idle(summary))
    await set_up(hass, entry)
    # Starting up shows where things are, without replaying the last charge.
    assert hass.states.get(BATTERY).state == "80"
    states = track(hass)
    logged = idle(
        summary, startedAt="2026-12-22T22:00:00.000Z", endedAt="2026-12-23T08:00:00.000Z", socStart=22, socEnd=71
    )
    await answer(aioclient_mock, json=logged)
    await poll(hass, freezer)
    assert states == ["22", "71"]
    # The next poll changes nothing.
    await poll(hass, freezer)
    assert states == ["22", "71"]


async def test_older_charge_after_a_delete_is_not_replayed(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    summary: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await answer(aioclient_mock, json=idle(summary))
    await set_up(hass, entry)
    states = track(hass)
    older = idle(
        summary, startedAt="2026-12-10T08:00:00.000Z", endedAt="2026-12-10T12:00:00.000Z", socStart=20, socEnd=70
    )
    await answer(aioclient_mock, json=older)
    await poll(hass, freezer)
    assert states == ["70"]


async def test_wevie_without_start_levels(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    summary: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A wevie from before the start time and level were sent: the end level, as before."""
    first = idle(summary)
    for field in ("startedAt", "socStart"):
        del first["vehicles"]["12"]["lastCharge"][field]
    await answer(aioclient_mock, json=first)
    await set_up(hass, entry)
    states = track(hass)
    newer = idle(summary, endedAt="2026-12-23T08:00:00.000Z", socEnd=71)
    for field in ("startedAt", "socStart"):
        del newer["vehicles"]["12"]["lastCharge"][field]
    await answer(aioclient_mock, json=newer)
    await poll(hass, freezer)
    assert states == ["71"]
    assert hass.states.get(BATTERY).attributes["battery_at_start"] is None
