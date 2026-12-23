"""The wevie integration: a person's vehicle logbook as Home Assistant devices and sensors."""

from __future__ import annotations

from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import WevieClient
from .const import DOMAIN
from .coordinator import WevieConfigEntry, WevieCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: WevieConfigEntry) -> bool:
    client = WevieClient(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY])
    coordinator = WevieCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WevieConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: WevieConfigEntry, device: dr.DeviceEntry
) -> bool:
    """A vehicle's device can be deleted once the vehicle is gone from wevie."""
    vehicles = entry.runtime_data.data.vehicles
    return not any(domain == DOMAIN and identifier in vehicles for domain, identifier in device.identifiers)
