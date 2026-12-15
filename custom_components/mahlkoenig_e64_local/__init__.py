"""Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from pathlib import Path

import aiohttp

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform, __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import E64AuthError, E64CertificateError, E64Client, E64Error
from .cloud import SyncCloudClient
from .cloud_coordinator import E64CloudCoordinator
from .const import (
    CONF_CERT_FINGERPRINT,
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_USERNAME,
    CONF_GBS_ENABLED,
    CONF_GBS_MACHINE_ENTITY,
    CONF_GBS_PORT,
    CONF_GBS_TIMER_ENTITY,
    CONF_GBS_WEIGHT_ENTITY,
    DEFAULT_GBS_PORT,
    DOMAIN,
    ISSUE_CERT_CHANGED,
)
from .coordinator import E64ConfigEntry, E64Coordinator, E64RuntimeData
from .gbs import E64GrindBySync

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.SENSOR,
    Platform.SWITCH,
]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Dashboard/view strategy "custom:mahlkoenig-e64", loaded by the frontend
# automatically (no manual dashboard resource needed).
STRATEGY_URL = f"/{DOMAIN}/mahlkoenig-e64-strategy.js"
STRATEGY_FILE = Path(__file__).parent / "frontend" / "mahlkoenig-e64-strategy.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard strategy and register it with the frontend."""
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STRATEGY_URL, str(STRATEGY_FILE), cache_headers=False)]
    )
    # The version in the URL makes browsers fetch the new file after an update.
    add_extra_js_url(hass, f"{STRATEGY_URL}?v={integration.version}")
    return True


def create_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """Own session that keeps cookies for an IP host (needed for PHPSESSID).

    A separate session (not Home Assistant's shared one) because it holds the
    grinder's login cookie and is closed again by this integration. TLS is
    checked per request against the pinned certificate fingerprint
    (see api.E64Client).
    """
    return aiohttp.ClientSession(
        cookie_jar=aiohttp.CookieJar(unsafe=True),
        headers={"User-Agent": f"HomeAssistant/{HA_VERSION} {DOMAIN}"},
    )


async def async_setup_entry(hass: HomeAssistant, entry: E64ConfigEntry) -> bool:
    """Set up the grinder from a config entry."""
    session = create_session(hass)
    client = E64Client(
        session,
        entry.data[CONF_HOST],
        entry.data.get(CONF_PASSWORD),
        entry.data.get(CONF_CERT_FINGERPRINT),
    )
    try:
        device_info = await client.async_get_device_info()
    except E64AuthError as err:
        await session.close()
        raise ConfigEntryAuthFailed(str(err)) from err
    except E64CertificateError as err:
        await session.close()
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"{ISSUE_CERT_CHANGED}_{entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_CERT_CHANGED,
            translation_placeholders={"title": entry.title},
        )
        raise ConfigEntryNotReady("Grinder certificate changed") from err
    except E64Error as err:
        await session.close()
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = E64Coordinator(hass, entry, client, device_info)
    try:
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await session.close()
        raise

    entry.runtime_data = E64RuntimeData(session=session, client=client, coordinator=coordinator)
    if entry.data.get(CONF_CLOUD_USERNAME) and entry.data.get(CONF_CLOUD_PASSWORD):
        # Optional and read-only. A failing cloud never blocks the local setup.
        cloud = E64CloudCoordinator(
            hass,
            entry,
            SyncCloudClient(
                async_get_clientsession(hass),
                entry.data[CONF_CLOUD_USERNAME],
                entry.data[CONF_CLOUD_PASSWORD],
            ),
            device_info.serial,
        )
        await cloud.async_refresh()
        entry.runtime_data.cloud = cloud
    if entry.options.get(CONF_GBS_ENABLED) and entry.options.get(CONF_GBS_WEIGHT_ENTITY):
        gbs = E64GrindBySync(
            hass,
            entry,
            port=int(entry.options.get(CONF_GBS_PORT, DEFAULT_GBS_PORT)),
            weight_entity=entry.options[CONF_GBS_WEIGHT_ENTITY],
            timer_entity=entry.options.get(CONF_GBS_TIMER_ENTITY) or None,
            machine_entity=entry.options.get(CONF_GBS_MACHINE_ENTITY) or None,
        )
        await gbs.async_start()
        entry.runtime_data.gbs = gbs
    coordinator.async_setup_triggers()
    entry.async_on_unload(coordinator.async_stop_triggers)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: E64ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        if entry.runtime_data.gbs is not None:
            await entry.runtime_data.gbs.async_stop()
        await entry.runtime_data.session.close()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: E64ConfigEntry) -> None:
    """Clean up repair issues when the entry is removed."""
    registry = ir.async_get(hass)
    for domain, issue_id in list(registry.issues):
        if domain == DOMAIN and entry.entry_id in issue_id:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
