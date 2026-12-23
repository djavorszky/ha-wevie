"""Shared base for a vehicle's entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Vehicle
from .const import DOMAIN
from .coordinator import WevieCoordinator

POWERTRAINS = {"bev": "Electric", "phev": "Plug-in hybrid", "hev": "Hybrid", "ice": "Petrol or diesel"}


class WevieEntity(CoordinatorEntity[WevieCoordinator]):
    """An entity of one vehicle, which is a device. It reads the vehicle by id, so renames and new vehicles keep it."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: WevieCoordinator, vehicle: Vehicle, key: str) -> None:
        super().__init__(coordinator)
        self.vehicle_id = str(vehicle.id)
        self._attr_unique_id = f"{vehicle.id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self.vehicle_id)},
            name=vehicle.name,
            manufacturer="wevie",
            model=POWERTRAINS.get(vehicle.powertrain, vehicle.powertrain),
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=coordinator.client.base_url,
        )

    @property
    def vehicle(self) -> Vehicle | None:
        return self.coordinator.data.vehicles.get(self.vehicle_id)

    @property
    def available(self) -> bool:
        # A vehicle deleted in wevie leaves its entities unavailable until the person removes the device.
        return super().available and self.vehicle is not None
