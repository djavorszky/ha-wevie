"""A vehicle's figures from wevie as sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfEnergy, UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import MAINTENANCE_STATUSES, Summary, Vehicle
from .coordinator import WevieConfigEntry, WevieCoordinator
from .entity import WevieEntity

PARALLEL_UPDATES = 0

BATTERY = "last_charge_soc"

LENGTH = {"km": UnitOfLength.KILOMETERS, "mi": UnitOfLength.MILES}


@dataclass(frozen=True, kw_only=True)
class WevieSensorDescription(SensorEntityDescription):
    """value reads the figure; applies says whether the vehicle has it at all (a car without a tank has no refuels)."""

    value: Callable[[Vehicle], float | int | str | date | datetime | None]
    applies: Callable[[Vehicle], bool] = lambda _: True
    # The unit from the vehicle and the account, for distances and money.
    unit: Callable[[Vehicle, Summary], str | None] | None = None
    # A sum for the calendar month that wevie's `month` covers: Home Assistant's statistics restart it each month.
    monthly: bool = False
    attributes: Callable[[Vehicle], dict[str, Any]] | None = None


def _money(_: Vehicle, summary: Summary) -> str:
    return summary.currency


def _distance(vehicle: Vehicle, _: Summary) -> str:
    return LENGTH[vehicle.odometer_unit]


def _charges(vehicle: Vehicle) -> bool:
    return vehicle.can_charge


def _refuels(vehicle: Vehicle) -> bool:
    return vehicle.can_refuel


MONEY = {"device_class": SensorDeviceClass.MONETARY, "unit": _money, "suggested_display_precision": 0}

SENSORS: tuple[WevieSensorDescription, ...] = (
    # Charging, for electric cars and plug-in hybrids.
    WevieSensorDescription(
        key="last_charge_ended",
        translation_key="last_charge_ended",
        device_class=SensorDeviceClass.TIMESTAMP,
        applies=_charges,
        value=lambda v: v.last_charge and v.last_charge.ended_at,
        attributes=lambda v: {"provider": v.last_charge.provider} if v.last_charge else {},
    ),
    WevieSensorDescription(
        key="last_charge_energy",
        translation_key="last_charge_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        applies=_charges,
        value=lambda v: v.last_charge and v.last_charge.energy_kwh,
    ),
    WevieSensorDescription(
        key="last_charge_cost",
        translation_key="last_charge_cost",
        applies=_charges,
        value=lambda v: v.last_charge and v.last_charge.cost,
        **MONEY,
    ),
    # The battery level the charges record; WevieBattery below. The key is the old "battery after last charge"
    # sensor's, so the entity and its history carry over.
    WevieSensorDescription(
        key=BATTERY,
        translation_key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        applies=_charges,
        value=lambda v: v.last_charge and v.last_charge.soc_end,
    ),
    WevieSensorDescription(
        key="month_energy",
        translation_key="month_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        monthly=True,
        applies=_charges,
        value=lambda v: v.month.energy_kwh,
        attributes=lambda v: {"charges": v.month.charges},
    ),
    WevieSensorDescription(
        key="month_charging_cost",
        translation_key="month_charging_cost",
        monthly=True,
        applies=_charges,
        value=lambda v: v.month.charging_cost,
        **MONEY,
    ),
    WevieSensorDescription(
        key="month_price_per_kwh",
        translation_key="month_price_per_kwh",
        unit=lambda _, s: f"{s.currency}/{UnitOfEnergy.KILO_WATT_HOUR}",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        applies=_charges,
        value=lambda v: v.month.price_per_kwh,
    ),
    # Refuelling, for anything with a tank.
    WevieSensorDescription(
        key="last_refuel",
        translation_key="last_refuel",
        device_class=SensorDeviceClass.TIMESTAMP,
        applies=_refuels,
        value=lambda v: v.last_refuel and v.last_refuel.at,
        attributes=lambda v: (
            {"quantity": v.last_refuel.quantity, "unit": v.last_refuel.unit, "provider": v.last_refuel.provider}
            if v.last_refuel
            else {}
        ),
    ),
    WevieSensorDescription(
        key="last_refuel_cost",
        translation_key="last_refuel_cost",
        applies=_refuels,
        value=lambda v: v.last_refuel and v.last_refuel.cost,
        **MONEY,
    ),
    WevieSensorDescription(
        key="month_fuel_cost",
        translation_key="month_fuel_cost",
        monthly=True,
        applies=_refuels,
        value=lambda v: v.month.fuel_cost,
        attributes=lambda v: {"refuels": v.month.refuels, "quantity": v.month.fuel_quantity},
        **MONEY,
    ),
    # Every vehicle.
    WevieSensorDescription(
        key="month_expenses",
        translation_key="month_expenses",
        monthly=True,
        value=lambda v: v.month.expenses,
        **MONEY,
    ),
    WevieSensorDescription(
        key="month_total_cost",
        translation_key="month_total_cost",
        monthly=True,
        value=lambda v: v.month.total_cost,
        **MONEY,
    ),
    WevieSensorDescription(
        key="odometer",
        translation_key="odometer",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        unit=_distance,
        suggested_display_precision=0,
        value=lambda v: v.odometer,
        attributes=lambda v: {"read_at": v.odometer_at.isoformat()} if v.odometer_at else {},
    ),
    WevieSensorDescription(
        key="maintenance",
        translation_key="maintenance",
        device_class=SensorDeviceClass.ENUM,
        options=list(MAINTENANCE_STATUSES),
        value=lambda v: v.maintenance.status,
    ),
    WevieSensorDescription(
        key="maintenance_due",
        translation_key="maintenance_due",
        device_class=SensorDeviceClass.DATE,
        value=lambda v: v.maintenance.due_on,
        attributes=lambda v: {"days_left": v.maintenance.days_left},
    ),
    WevieSensorDescription(
        key="maintenance_distance_left",
        translation_key="maintenance_distance_left",
        device_class=SensorDeviceClass.DISTANCE,
        unit=_distance,
        suggested_display_precision=0,
        value=lambda v: v.maintenance.distance_left,
        attributes=lambda v: {"due_odometer": v.maintenance.due_odometer},
    ),
    WevieSensorDescription(
        key="maintenance_forecast",
        translation_key="maintenance_forecast",
        device_class=SensorDeviceClass.DATE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda v: v.maintenance.forecast_on,
    ),
)


def month_start(summary: Summary) -> datetime | None:
    """The first instant of wevie's `month` (YYYY-MM) in the account's zone."""
    try:
        year, month = (int(part) for part in summary.month.split("-"))
        return datetime(year, month, 1, tzinfo=ZoneInfo(summary.time_zone))
    except (ValueError, KeyError):
        return None


async def async_setup_entry(
    hass: HomeAssistant, entry: WevieConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new_vehicles() -> None:
        # Vehicles added in wevie appear at the next poll, without reloading the integration.
        new = [v for key, v in coordinator.data.vehicles.items() if key not in known]
        known.update(str(v.id) for v in new)
        async_add_entities(
            (WevieBattery if description.key == BATTERY else WevieSensor)(coordinator, vehicle, description)
            for vehicle in new
            for description in SENSORS
            if description.applies(vehicle)
        )

    add_new_vehicles()
    entry.async_on_unload(coordinator.async_add_listener(add_new_vehicles))


class WevieSensor(WevieEntity, SensorEntity):
    entity_description: WevieSensorDescription

    def __init__(self, coordinator: WevieCoordinator, vehicle: Vehicle, description: WevieSensorDescription) -> None:
        super().__init__(coordinator, vehicle, description.key)
        self.entity_description = description
        if description.monthly:
            self._attr_state_class = SensorStateClass.TOTAL

    @property
    def native_value(self) -> float | int | str | date | datetime | None:
        vehicle = self.vehicle
        return None if vehicle is None else self.entity_description.value(vehicle)

    @property
    def native_unit_of_measurement(self) -> str | None:
        vehicle = self.vehicle
        if self.entity_description.unit and vehicle is not None:
            return self.entity_description.unit(vehicle, self.coordinator.data)
        return self.entity_description.native_unit_of_measurement

    @property
    def last_reset(self) -> datetime | None:
        return month_start(self.coordinator.data) if self.entity_description.monthly else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        vehicle = self.vehicle
        if vehicle is None or self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(vehicle)


class WevieBattery(WevieSensor):
    """The battery level the charges record: the level at the start while a charge runs, the level at the end after.

    So the history steps down to where the battery was before each charge, and up to where the charge left it. A
    charge started in wevie shows its start level from then on. A charge logged only once it was over arrives whole,
    so its start level is shown for a moment before its end level, when it is logged; the attributes keep both
    levels and times as wevie has them.
    """

    def __init__(self, coordinator: WevieCoordinator, vehicle: Vehicle, description: WevieSensorDescription) -> None:
        super().__init__(coordinator, vehicle, description)
        # The end of the newest finished charge shown, and the start of the running charge shown, if any.
        self._ended_at = vehicle.last_charge.ended_at if vehicle.last_charge else None
        self._running_since = vehicle.charge_started_at if vehicle.charging else None
        self._moment: int | None = None

    @callback
    def _handle_coordinator_update(self) -> None:
        vehicle = self.vehicle
        charge = vehicle.last_charge if vehicle else None
        if vehicle is not None and vehicle.charging:
            self._running_since = vehicle.charge_started_at
        elif charge is not None and (self._ended_at is None or charge.ended_at > self._ended_at):
            # A newer charge has finished. If its start was never shown, show it now, before its end.
            seen_start = self._running_since is not None and self._running_since == charge.started_at
            if charge.soc_start is not None and charge.soc_end is not None and not seen_start:
                self._moment = charge.soc_start
                self.async_write_ha_state()
                self._moment = None
            self._ended_at = charge.ended_at
            self._running_since = None
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> int | None:
        vehicle = self.vehicle
        if vehicle is None:
            return None
        if self._moment is not None:
            return self._moment
        if vehicle.charging and vehicle.charge_soc_start is not None:
            return vehicle.charge_soc_start
        return vehicle.last_charge.soc_end if vehicle.last_charge else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        vehicle = self.vehicle
        if vehicle is None:
            return None
        if vehicle.charging:
            started_at, soc_start, ended_at, soc_end = vehicle.charge_started_at, vehicle.charge_soc_start, None, None
        elif vehicle.last_charge:
            charge = vehicle.last_charge
            started_at, soc_start, ended_at, soc_end = (
                charge.started_at,
                charge.soc_start,
                charge.ended_at,
                charge.soc_end,
            )
        else:
            return None
        return {
            "charging": vehicle.charging,
            "battery_at_start": soc_start,
            "battery_at_end": soc_end,
            "started_at": started_at.isoformat() if started_at else None,
            "ended_at": ended_at.isoformat() if ended_at else None,
        }
