"""Diagnostics for bug reports, without the key."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from .coordinator import WevieConfigEntry

TO_REDACT = {CONF_API_KEY, "provider"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: WevieConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "summary": async_redact_data(asdict(coordinator.data), TO_REDACT) if coordinator.data else None,
    }
