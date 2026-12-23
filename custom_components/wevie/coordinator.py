"""Polls wevie's summary for one account."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Summary, WevieAuthError, WevieClient, WevieConnectionError, WeviePlanError, WevieResponseError
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type WevieConfigEntry = ConfigEntry[WevieCoordinator]


class WevieCoordinator(DataUpdateCoordinator[Summary]):
    """One poll of /api/home-assistant feeds every vehicle's entities."""

    config_entry: WevieConfigEntry

    def __init__(self, hass: HomeAssistant, entry: WevieConfigEntry, client: WevieClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client

    async def _async_update_data(self) -> Summary:
        try:
            return await self.client.summary()
        except WevieAuthError as err:
            # Starts the reauthentication flow, where the person pastes a new key.
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth") from err
        except WeviePlanError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="needs_plus") from err
        except WevieConnectionError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        except WevieResponseError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="bad_response", translation_placeholders={"error": str(err)}
            ) from err
