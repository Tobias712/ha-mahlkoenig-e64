"""Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

import aiohttp

from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import E64AuthError, E64Client, E64Error
from .coordinator import E64ConfigEntry, E64Coordinator, E64RuntimeData

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]


def create_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """Create a session that keeps cookies for an IP host (needed for PHPSESSID)."""
    return async_create_clientsession(
        hass,
        verify_ssl=False,
        auto_cleanup=False,
        cookie_jar=aiohttp.CookieJar(unsafe=True),
    )


async def async_setup_entry(hass: HomeAssistant, entry: E64ConfigEntry) -> bool:
    """Set up the grinder from a config entry."""
    session = create_session(hass)
    client = E64Client(session, entry.data[CONF_HOST], entry.data.get(CONF_PASSWORD))
    try:
        device_info = await client.async_get_device_info()
    except E64AuthError as err:
        await session.close()
        raise ConfigEntryAuthFailed(str(err)) from err
    except E64Error as err:
        await session.close()
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = E64Coordinator(hass, entry, client)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await session.close()
        raise

    entry.runtime_data = E64RuntimeData(
        session=session, client=client, coordinator=coordinator, device_info=device_info
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: E64ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.session.close()
    return unloaded
