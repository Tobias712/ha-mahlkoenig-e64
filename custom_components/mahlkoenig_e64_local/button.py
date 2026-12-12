"""Button for the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import E64ConfigEntry
from .entity import E64Entity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E64ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([E64RefreshButton(entry)])


class E64RefreshButton(E64Entity, ButtonEntity):
    """Download the grinder database now (for example when a shot is missing)."""

    _attr_translation_key = "refresh"
    _attr_icon = "mdi:database-refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "refresh")

    async def async_press(self) -> None:
        """Download now, unless the last download was less than a minute ago."""
        coordinator = self.coordinator
        wait = coordinator.seconds_until_download_allowed()
        if wait:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="refresh_too_soon",
                translation_placeholders={"seconds": str(wait)},
            )
        await coordinator.async_refresh()
        if not coordinator.last_update_success:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="refresh_failed")
