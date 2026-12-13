"""Binary sensors for the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .alerts import describe, highest_urgency, urgency_label
from .coordinator import E64ConfigEntry
from .entity import E64Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E64ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    async_add_entities([E64ProblemSensor(entry), E64ShotPendingSensor(entry)])


class E64ProblemSensor(E64Entity, BinarySensorEntity):
    """On while the grinder reports an active alert."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problem"

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "problem")

    @property
    def is_on(self) -> bool:
        """Return True if any alert is active."""
        return bool(self.coordinator.data.active_alerts)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """List the active alerts."""
        names = [a.name for a in self.coordinator.data.active_alerts]
        language = self.hass.config.language
        urgency = highest_urgency(names)
        return {
            "alerts": names,
            "messages": [
                f"{d['title']}: {d['hint']}" if d["hint"] else d["title"]
                for d in (describe(n, language) for n in names)
            ],
            "highest_urgency": urgency,
            "highest_urgency_label": urgency_label(urgency, language),
        }


class E64ShotPendingSensor(E64Entity, BinarySensorEntity):
    """On while the newest grind still waits for its shot data from the scale."""

    _attr_translation_key = "shot_pending"
    _attr_icon = "mdi:timer-sand"

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "shot_pending")

    @property
    def is_on(self) -> bool:
        """Return True if the last grind is newer than the last shot."""
        return self.coordinator.data.shot_pending
