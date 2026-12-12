"""Event entities: one event per new grind and per new shot.

Better suited for automations ("on every shot ...") than the "last ..."
sensors, because two identical shots still produce two events.
"""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import E64ConfigEntry
from .entity import E64Entity

PARALLEL_UPDATES = 0

EVENT_GRIND = "grind"
EVENT_SHOT = "shot"
EVENT_RECIPE_CHANGED = "recipe_changed"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E64ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up event entities."""
    async_add_entities([E64GrindEvent(entry), E64ShotEvent(entry), E64RecipeChangeEvent(entry)])


class E64GrindEvent(E64Entity, EventEntity):
    """Fires for every new grind found in the database."""

    _attr_translation_key = "grind"
    _attr_event_types = [EVENT_GRIND]

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "grind_event")
        # Do not replay history: start after the newest grind already known.
        last = self.coordinator.data.last_grind if self.coordinator.data else None
        self._last_id = last.grind_id if last else 0

    @callback
    def _handle_coordinator_update(self) -> None:
        new = [g for g in self.coordinator.data.recent_grinds if g.grind_id > self._last_id]
        for grind in new:
            self._trigger_event(
                EVENT_GRIND,
                {
                    "grind_id": grind.grind_id,
                    "time": grind.time.isoformat() if grind.time else None,
                    "weight_g": grind.weight_g,
                    "duration_s": grind.duration_s,
                    "disc_distance_um": grind.disc_distance_um,
                    "recipe": self.coordinator.data.segment_label(grind.segment_key),
                    "recipe_index": grind.recipe_index,
                    "recipe_type": grind.recipe_type,
                    "successful": grind.successful,
                    "trigger": grind.trigger,
                    "dose_deviation_g": grind.dose_deviation_g,
                    "target_mode": grind.target.mode if grind.target else None,
                    "target_dose_g": grind.target.dose_g if grind.target else None,
                    "target_coarseness": grind.target.coarseness if grind.target else None,
                },
            )
            self._last_id = grind.grind_id
        if new:
            self.async_write_ha_state()
        else:
            super()._handle_coordinator_update()


class E64ShotEvent(E64Entity, EventEntity):
    """Fires for every new shot reported by the Sync Scale."""

    _attr_translation_key = "shot"
    _attr_event_types = [EVENT_SHOT]

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "shot_event")
        last = self.coordinator.data.last_brew if self.coordinator.data else None
        self._last_id = last.brew_id if last else 0

    @callback
    def _handle_coordinator_update(self) -> None:
        new = [b for b in self.coordinator.data.recent_brews if b.brew_id > self._last_id]
        for brew in new:
            self._trigger_event(
                EVENT_SHOT,
                {
                    "brew_id": brew.brew_id,
                    "grind_id": brew.grind_id,
                    "grind_time": brew.grind_time.isoformat() if brew.grind_time else None,
                    "yield_g": brew.yield_g,
                    "duration_s": brew.duration_s,
                    "dose_g": brew.dose_g,
                    "ratio": brew.ratio,
                    "valid": brew.valid,
                    "recipe": self.coordinator.data.segment_label(brew.segment_key),
                    "recipe_index": brew.recipe_index,
                    "target_yield_g": brew.target_yield_g,
                    "yield_deviation_g": brew.yield_deviation_g,
                    "target_brew_time_s": brew.target_time_s,
                    "time_deviation_s": brew.time_deviation_s,
                },
            )
            self._last_id = brew.brew_id
        if new:
            self.async_write_ha_state()
        else:
            super()._handle_coordinator_update()


class E64RecipeChangeEvent(E64Entity, EventEntity):
    """Fires when a recipe slot was reconfigured on the grinder.

    Use it in an automation to send a push notification; the naming dialog
    itself is a repair issue (Settings → Repairs).
    """

    _attr_translation_key = "recipe_changed"
    _attr_event_types = [EVENT_RECIPE_CHANGED]

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "recipe_changed_event")

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self.coordinator.data
        fired = False
        for key in self.coordinator.new_segments:
            segment = data.segments.get(key)
            if segment is None:
                continue
            self._trigger_event(
                EVENT_RECIPE_CHANGED,
                {
                    "slot": segment.slot,
                    "recipe_type": segment.recipe_type,
                    "mode": segment.mode,
                    "icon": segment.icon,
                    "recipe": data.segment_label(key),
                    "named": key in data.segment_names,
                },
            )
            fired = True
        if fired:
            self.async_write_ha_state()
        else:
            super()._handle_coordinator_update()
