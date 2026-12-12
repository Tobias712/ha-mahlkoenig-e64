"""Diagnostics (Settings → Devices & services → Download diagnostics)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import CONF_CERT_FINGERPRINT
from .coordinator import E64ConfigEntry

TO_REDACT = {CONF_PASSWORD, CONF_HOST, CONF_CERT_FINGERPRINT, "serial", "mac"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: E64ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics. The grinder database itself is never included."""
    coordinator = entry.runtime_data.coordinator
    data = coordinator.data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "device": async_redact_data(asdict(coordinator.device_info), TO_REDACT),
        "polling": {
            "trigger_mode": coordinator.trigger_mode,
            "update_interval_s": coordinator.update_interval.total_seconds()
            if coordinator.update_interval
            else None,
            "certificate_pinned": entry.runtime_data.client.is_pinned,
            "downloads_since_start": coordinator.download_count,
            "last_download": coordinator.last_download.isoformat()
            if coordinator.last_download
            else None,
            "next_scheduled_download": coordinator.next_scheduled_download.isoformat()
            if coordinator.next_scheduled_download
            else None,
            "last_update_success": coordinator.last_update_success,
        },
        "data": {
            "schema_version": data.schema_version,
            "grinds_total": data.grinds_total,
            "brews_total": data.brews_total,
            "recipes": len(data.recipes),
            "active_alerts": [a.name for a in data.active_alerts],
            "last_grind": asdict(data.last_grind) if data.last_grind else None,
            "last_brew": asdict(data.last_brew) if data.last_brew else None,
        }
        if data
        else None,
    }
