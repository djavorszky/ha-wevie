"""Whether a vehicle is charging: a charge started in wevie and not finished yet."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Vehicle
from .coordinator import WevieConfigEntry, WevieCoordinator
from .entity import WevieEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: WevieConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new_vehicles() -> None:
        new = [v for key, v in coordinator.data.vehicles.items() if key not in known and v.can_charge]
        known.update(str(v.id) for v in new)
        async_add_entities(WevieCharging(coordinator, vehicle) for vehicle in new)

    add_new_vehicles()
    entry.async_on_unload(coordinator.async_add_listener(add_new_vehicles))


class WevieCharging(WevieEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_translation_key = "charging"

    def __init__(self, coordinator: WevieCoordinator, vehicle: Vehicle) -> None:
        super().__init__(coordinator, vehicle, "charging")

    @property
    def is_on(self) -> bool | None:
        vehicle = self.vehicle
        return None if vehicle is None else vehicle.charging

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        vehicle = self.vehicle
        if vehicle is None or not vehicle.charging:
            return None
        return {
            "started_at": vehicle.charge_started_at.isoformat() if vehicle.charge_started_at else None,
            "battery_at_start": vehicle.charge_soc_start,
        }
