"""Data update coordinator for the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import DeviceInfo, E64AuthError, E64Client, E64Error
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN
from .parser import DatabaseError, GrinderData, parse_database

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class E64RuntimeData:
    """Objects kept for one config entry."""

    session: aiohttp.ClientSession
    client: E64Client
    coordinator: E64Coordinator
    device_info: DeviceInfo


type E64ConfigEntry = ConfigEntry[E64RuntimeData]


class E64Coordinator(DataUpdateCoordinator[GrinderData]):
    """Download and parse the grinder database periodically."""

    config_entry: E64ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: E64ConfigEntry, client: E64Client) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client

    async def _async_update_data(self) -> GrinderData:
        try:
            raw = await self.client.async_download_database()
        except E64AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except E64Error as err:
            raise UpdateFailed(str(err)) from err

        since = dt_util.start_of_local_day()
        try:
            return await self.hass.async_add_executor_job(parse_database, raw, since)
        except DatabaseError as err:
            # Most likely a copy taken while the grinder was writing; keep the
            # previous values and try again on the next run.
            raise UpdateFailed(f"Unusable database copy: {err}") from err
