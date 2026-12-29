"""Every entity's state and attributes for the fixture, as a snapshot (tests/snapshots/)."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, snapshot_platform
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from syrupy.assertion import SnapshotAssertion

from .conftest import set_up


@pytest.mark.parametrize("platform", [Platform.BINARY_SENSOR, Platform.SENSOR])
async def test_entities(
    hass: HomeAssistant,
    platform: Platform,
    wevie: AiohttpClientMocker,
    entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    with patch("custom_components.wevie.PLATFORMS", [platform]):
        await set_up(hass, entry)
    await snapshot_platform(hass, entity_registry, snapshot, entry.entry_id)


async def test_figures(hass: HomeAssistant, wevie: AiohttpClientMocker, entry: MockConfigEntry) -> None:
    """The figures a person looks at, spelled out so a snapshot update cannot quietly change them."""
    await set_up(hass, entry)
    state = hass.states.get

    assert state("sensor.niro_last_charge").state == "2026-12-20T06:00:00+00:00"
    assert state("sensor.niro_last_charge").attributes["provider"] == "Home"
    assert state("sensor.niro_last_charge_energy").state == "30.5"
    assert state("sensor.niro_last_charge_cost").attributes["unit_of_measurement"] == "HUF"
    assert state("sensor.niro_charging_cost_this_month").state == "5500"
    assert state("sensor.niro_charging_cost_this_month").attributes["last_reset"] == "2026-12-01T00:00:00+01:00"
    assert state("sensor.niro_price_per_kwh_this_month").attributes["unit_of_measurement"] == "HUF/kWh"
    assert state("sensor.niro_maintenance").state == "soon"
    assert state("sensor.niro_maintenance_due").state == "2027-01-14"
    assert state("binary_sensor.niro_charging").attributes["battery_at_start"] == 35
    assert state("sensor.niro_battery_according_to_charges").state == "35"
    assert state("sensor.niro_last_refuel") is None

    # Miles convert to the metric unit system tests run in.
    assert state("sensor.outlander_odometer").attributes["unit_of_measurement"] == "km"
    assert state("sensor.outlander_last_charge_cost").state == "unknown"
    assert state("sensor.outlander_price_per_kwh_this_month").state == "unknown"
    assert state("sensor.outlander_last_refuel").attributes["provider"] == "MOL"

    assert state("binary_sensor.golf_charging") is None
    assert state("sensor.golf_odometer").state == "unknown"
    assert state("sensor.golf_maintenance").state == "due"
