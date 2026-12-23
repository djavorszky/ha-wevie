"""Setting up, polling, vehicles coming and going, and failures while polling."""

from __future__ import annotations

from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.wevie.const import DOMAIN, SCAN_INTERVAL

from .conftest import SUMMARY_URL, set_up


async def poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def answer(aioclient_mock: AiohttpClientMocker, **kwargs: Any) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(SUMMARY_URL, **kwargs)


async def test_sets_up_and_unloads(hass: HomeAssistant, wevie: AiohttpClientMocker, entry: MockConfigEntry) -> None:
    await set_up(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_retries_when_wevie_is_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(SUMMARY_URL, status=503)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_a_device_per_vehicle(
    hass: HomeAssistant, wevie: AiohttpClientMocker, entry: MockConfigEntry, device_registry: dr.DeviceRegistry
) -> None:
    await set_up(hass, entry)
    devices = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    assert sorted((d.name, d.model) for d in devices) == [
        ("Golf", "Petrol or diesel"),
        ("Niro", "Electric"),
        ("Outlander", "Plug-in hybrid"),
    ]


async def test_polls_and_follows_changes(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    summary: dict,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(SUMMARY_URL, json=summary)
    await set_up(hass, entry)
    assert hass.states.get("binary_sensor.niro_charging").state == "on"

    summary["vehicles"]["12"]["charging"] = False
    await answer(aioclient_mock, json=summary)
    await poll(hass, freezer)
    assert hass.states.get("binary_sensor.niro_charging").state == "off"


async def test_adds_a_new_vehicle_without_a_reload(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    summary: dict,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(SUMMARY_URL, json=summary)
    await set_up(hass, entry)
    assert hass.states.get("sensor.ioniq_odometer") is None

    summary["vehicles"]["30"] = {**summary["vehicles"]["12"], "id": 30, "name": "Ioniq", "odometer": 100}
    await answer(aioclient_mock, json=summary)
    await poll(hass, freezer)
    assert hass.states.get("sensor.ioniq_odometer").state == "100"
    assert hass.states.get("binary_sensor.ioniq_charging") is not None


async def test_a_removed_vehicle_goes_unavailable_and_can_be_deleted(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    summary: dict,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    device_registry: dr.DeviceRegistry,
    hass_ws_client: WebSocketGenerator,
) -> None:
    aioclient_mock.get(SUMMARY_URL, json=summary)
    await set_up(hass, entry)
    assert await async_setup_component(hass, "config", {})
    golf = device_registry.async_get_device_by_identifier((DOMAIN, "20"), entry.entry_id)
    niro = device_registry.async_get_device_by_identifier((DOMAIN, "12"), entry.entry_id)
    assert golf and niro

    del summary["vehicles"]["20"]
    await answer(aioclient_mock, json=summary)
    await poll(hass, freezer)
    assert hass.states.get("sensor.golf_odometer").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.niro_odometer").state == "18250"

    client = await hass_ws_client(hass)

    async def remove(device: dr.DeviceEntry) -> bool:
        await client.send_json_auto_id(
            {
                "type": "config/device_registry/remove_config_entry",
                "config_entry_id": entry.entry_id,
                "device_id": device.id,
            }
        )
        return (await client.receive_json())["success"]

    assert not await remove(niro)
    assert await remove(golf)


async def test_marks_entities_unavailable_while_wevie_is_down(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    summary: dict,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(SUMMARY_URL, json=summary)
    await set_up(hass, entry)
    await answer(aioclient_mock, status=502)
    await poll(hass, freezer)
    assert hass.states.get("sensor.niro_odometer").state == STATE_UNAVAILABLE

    await answer(aioclient_mock, json=summary)
    await poll(hass, freezer)
    assert hass.states.get("sensor.niro_odometer").state == "18250"


async def test_asks_for_a_new_key_when_wevie_stops_accepting_it(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    summary: dict,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(SUMMARY_URL, json=summary)
    await set_up(hass, entry)
    await answer(aioclient_mock, status=401)
    await poll(hass, freezer)
    flows = hass.config_entries.flow.async_progress()
    assert [(flow["handler"], flow["context"]["source"]) for flow in flows] == [(DOMAIN, "reauth")]
