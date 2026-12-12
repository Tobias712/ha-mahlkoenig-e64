"""Coordinator for the optional, read-only Mahlkönig Sync cloud data."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .cloud import CloudAuthError, CloudError, CloudSnapshot, SyncCloudClient
from .const import CLOUD_SCAN_INTERVAL, DOMAIN, ISSUE_CLOUD_AUTH

if TYPE_CHECKING:
    from .coordinator import E64ConfigEntry

_LOGGER = logging.getLogger(__name__)


class E64CloudCoordinator(DataUpdateCoordinator[CloudSnapshot]):
    """Poll recipes and slot assignments from the cloud every 30 minutes.

    Independent of the local coordinator: a cloud outage or a rejected login
    only makes the cloud sensor unavailable, never the local entities.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: E64ConfigEntry,
        client: SyncCloudClient,
        serial: str | None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} cloud",
            update_interval=CLOUD_SCAN_INTERVAL,
        )
        self.client = client
        self._serial = serial

    @property
    def _issue_id(self) -> str:
        return f"{ISSUE_CLOUD_AUTH}_{self.config_entry.entry_id}"

    async def _async_update_data(self) -> CloudSnapshot:
        try:
            snapshot = await self.client.async_fetch(self._serial)
        except CloudAuthError as err:
            # Not ConfigEntryAuthFailed: that would ask for the grinder password.
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_CLOUD_AUTH,
                translation_placeholders={"title": self.config_entry.title},
            )
            raise UpdateFailed(f"Cloud login rejected: {err}") from err
        except CloudError as err:
            raise UpdateFailed(str(err)) from err
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)
        return snapshot
