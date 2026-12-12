"""Sensors for the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfMass, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import E64ConfigEntry
from .entity import E64Entity
from .parser import GrinderData

PARALLEL_UPDATES = 0

UNIT_MICROMETER = "µm"

type Value = float | int | str | datetime | None


@dataclass(frozen=True, kw_only=True)
class E64SensorDescription(SensorEntityDescription):
    """Describe a sensor."""

    value_fn: Callable[[GrinderData], Value]
    attrs_fn: Callable[[GrinderData], dict[str, Any] | None] = lambda _: None


def _grind(fn: Callable[[Any], Value]) -> Callable[[GrinderData], Value]:
    return lambda d: fn(d.last_grind) if d.last_grind else None


def _brew(fn: Callable[[Any], Value]) -> Callable[[GrinderData], Value]:
    return lambda d: fn(d.last_brew) if d.last_brew else None


def _recipe(fn: Callable[[Any], Value]) -> Callable[[GrinderData], Value]:
    return lambda d: fn(d.selected_recipe) if d.selected_recipe else None


def _grind_attrs(d: GrinderData) -> dict[str, Any] | None:
    g = d.last_grind
    if g is None:
        return None
    return {
        "successful": g.successful,
        "trigger": g.trigger,
        "recipe_index": g.recipe_index,
        "recipe_type": g.recipe_type,
        "grind_by_sync": g.gbs_enabled,
    }


def _recipe_attrs(d: GrinderData) -> dict[str, Any] | None:
    r = d.selected_recipe
    if r is None:
        return None
    return {
        "mode": r.mode,
        "recipe_type": r.recipe_type,
        "dose_g": r.dose_g,
        "coarseness": r.coarseness,
        "target_brew_time_s": r.brew_time_s,
        "target_yield_g": r.brew_weight_g,
        "all_recipes": {
            idx: {
                "active": rec.active,
                "mode": rec.mode,
                "dose_g": rec.dose_g,
                "coarseness": rec.coarseness,
                "target_yield_g": rec.brew_weight_g,
                "target_brew_time_s": rec.brew_time_s,
            }
            for idx, rec in d.recipes.items()
        },
    }


SENSORS: tuple[E64SensorDescription, ...] = (
    # Last grind
    E64SensorDescription(
        key="last_grind_time",
        translation_key="last_grind_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_grind(lambda g: g.time),
        attrs_fn=_grind_attrs,
    ),
    E64SensorDescription(
        key="last_grind_weight",
        translation_key="last_grind_weight",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_grind(lambda g: g.weight_g),
    ),
    E64SensorDescription(
        key="last_grind_duration",
        translation_key="last_grind_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_grind(lambda g: g.duration_s),
    ),
    E64SensorDescription(
        key="last_grind_disc_distance",
        translation_key="last_grind_disc_distance",
        native_unit_of_measurement=UNIT_MICROMETER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_grind(lambda g: g.disc_distance_um),
    ),
    # Last shot (Sync Scale)
    E64SensorDescription(
        key="last_shot_time",
        translation_key="last_shot_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_brew(lambda b: b.grind_time),
    ),
    E64SensorDescription(
        key="last_shot_yield",
        translation_key="last_shot_yield",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_brew(lambda b: b.yield_g),
    ),
    E64SensorDescription(
        key="last_shot_duration",
        translation_key="last_shot_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_brew(lambda b: b.duration_s),
    ),
    E64SensorDescription(
        key="last_shot_ratio",
        translation_key="last_shot_ratio",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=_brew(lambda b: b.ratio),
    ),
    # Counters
    E64SensorDescription(
        key="grinds_today",
        translation_key="grinds_today",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.grinds_since,
    ),
    E64SensorDescription(
        key="shots_today",
        translation_key="shots_today",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.brews_since,
    ),
    E64SensorDescription(
        key="grinds_total",
        translation_key="grinds_total",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.grinds_successful,
    ),
    E64SensorDescription(
        key="shots_total",
        translation_key="shots_total",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.brews_total,
    ),
    E64SensorDescription(
        key="total_ground",
        translation_key="total_ground",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        value_fn=lambda d: d.total_ground_kg,
    ),
    # Recipe
    E64SensorDescription(
        key="selected_recipe",
        translation_key="selected_recipe",
        value_fn=lambda d: d.selected_recipe_index,
        attrs_fn=_recipe_attrs,
    ),
    E64SensorDescription(
        key="recipe_dose",
        translation_key="recipe_dose",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=1,
        value_fn=_recipe(lambda r: r.dose_g),
    ),
    E64SensorDescription(
        key="recipe_target_yield",
        translation_key="recipe_target_yield",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=1,
        value_fn=_recipe(lambda r: r.brew_weight_g),
    ),
    E64SensorDescription(
        key="recipe_target_time",
        translation_key="recipe_target_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_display_precision=0,
        value_fn=_recipe(lambda r: r.brew_time_s),
    ),
    E64SensorDescription(
        key="recipe_coarseness",
        translation_key="recipe_coarseness",
        value_fn=_recipe(lambda r: r.coarseness),
    ),
    E64SensorDescription(
        key="predicted_grind_size",
        translation_key="predicted_grind_size",
        native_unit_of_measurement=UNIT_MICROMETER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.predicted_grind_size_um,
    ),
    # Status
    E64SensorDescription(
        key="active_alerts",
        translation_key="active_alerts",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: len(d.active_alerts),
        attrs_fn=lambda d: {
            "alerts": [
                {"name": a.name, "since": a.since.isoformat() if a.since else None}
                for a in d.active_alerts
            ]
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E64ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    entities: list[SensorEntity] = [E64Sensor(entry, description) for description in SENSORS]
    entities.append(E64LastDownloadSensor(entry))
    async_add_entities(entities)


class E64Sensor(E64Entity, SensorEntity):
    """A grinder sensor."""

    entity_description: E64SensorDescription

    def __init__(self, entry: E64ConfigEntry, description: E64SensorDescription) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Value:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        return self.entity_description.attrs_fn(self.coordinator.data)


class E64LastDownloadSensor(E64Entity, SensorEntity):
    """When the database was last downloaded (helps to verify the triggers)."""

    _attr_translation_key = "last_download"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: E64ConfigEntry) -> None:
        super().__init__(entry, "last_download")

    @property
    def native_value(self) -> datetime | None:
        """Return the time of the last successful download."""
        return self.coordinator.last_download

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Polling details."""
        nxt = self.coordinator.next_scheduled_download
        return {
            "trigger_mode": self.coordinator.trigger_mode,
            "downloads_since_start": self.coordinator.download_count,
            "next_scheduled_download": nxt.isoformat() if nxt else None,
        }
