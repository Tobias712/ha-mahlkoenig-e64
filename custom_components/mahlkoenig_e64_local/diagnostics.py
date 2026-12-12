"""Diagnostics (Settings → Devices & services → Download diagnostics)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import CONF_CERT_FINGERPRINT, CONF_CLOUD_PASSWORD, CONF_CLOUD_USERNAME
from .coordinator import E64ConfigEntry

TO_REDACT = {
    CONF_PASSWORD,
    CONF_HOST,
    CONF_CERT_FINGERPRINT,
    CONF_CLOUD_USERNAME,
    CONF_CLOUD_PASSWORD,
    "serial",
    "mac",
}


def _gbs(entry: E64ConfigEntry) -> dict[str, Any] | None:
    """State of the emulated machine and the last shot."""
    gbs = entry.runtime_data.gbs
    if gbs is None:
        return None
    shot = gbs.machine.last_shot
    return {
        "server_running": gbs.server_running,
        "port": gbs.port,
        "grinder_connected": gbs.machine.connected,
        "phase": gbs.machine.phase,
        "target_weight_g": gbs.machine.target_weight_g,
        "other_requests": list(gbs.recent_requests),
        "last_shot": asdict(shot) if shot else None,
        "last_detected": asdict(gbs.last_detected) if gbs.last_detected else None,
    }


def _cloud(entry: E64ConfigEntry) -> dict[str, Any] | None:
    """Cloud status without account data: counts and the field names it returned."""
    cloud = entry.runtime_data.cloud
    if cloud is None:
        return None
    snapshot = cloud.data
    return {
        "last_update_success": cloud.last_update_success,
        "slots": len(snapshot.slots) if snapshot else None,
        "slots_with_recipe": sum(1 for s in snapshot.slots if s.recipe) if snapshot else None,
        "recipes": len(snapshot.recipes) if snapshot else None,
        "field_names": snapshot.raw_keys if snapshot else None,
    }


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
        "cloud": _cloud(entry),
        "grind_by_sync": _gbs(entry),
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
