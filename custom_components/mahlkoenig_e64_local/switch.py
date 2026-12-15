"""Switch for the emulated Xenia of the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import E64ConfigEntry
from .entity import device_info
from .gbs import E64GrindBySync

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E64ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch when Grind-by-Sync runs without a machine entity."""
    gbs = entry.runtime_data.gbs
    if gbs is not None and not gbs.machine_entity:
        async_add_entities([E64XeniaSwitch(entry, gbs)])


class E64XeniaSwitch(SwitchEntity, RestoreEntity):
    """On: the emulated Xenia reports a ready machine. Off: it reports 'off'.

    For setups without a smart plug on the espresso machine: switch it by hand,
    from a dashboard or with an automation (e.g. together with the machine).
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "xenia"
    _attr_icon = "mdi:coffee-maker-outline"

    def __init__(self, entry: E64ConfigEntry, gbs: E64GrindBySync) -> None:
        self._gbs = gbs
        self._attr_unique_id = f"{entry.runtime_data.coordinator.device_identifier}_xenia"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        """Restore the last state (on after the first start)."""
        last = await self.async_get_last_state()
        self._gbs.set_manual_power(last is None or last.state != "off")

    @property
    def is_on(self) -> bool:
        """The Xenia reports 'on'."""
        return self._gbs.machine.powered

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Report a ready machine."""
        self._gbs.set_manual_power(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Report 'off'."""
        self._gbs.set_manual_power(False)
        self.async_write_ha_state()
