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
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .alerts import describe, highest_urgency, urgency_label
from .cloud import CloudSlot
from .const import DOMAIN
from .coordinator import E64ConfigEntry
from .entity import E64CloudEntity, E64Entity, device_info
from .gbs import E64GrindBySync
from .parser import GrinderData, type_label

PARALLEL_UPDATES = 0

UNIT_MICROMETER = "µm"

type Value = float | int | str | datetime | None


def _alert_attrs(data: GrinderData, language: str) -> dict[str, Any]:
    """Active alerts with readable text and urgency."""
    names = [a.name for a in data.active_alerts]
    urgency = highest_urgency(names)
    return {
        "alerts": [
            {
                **describe(a.name, language),
                "urgency_label": urgency_label(describe(a.name, language)["urgency"], language),
                "since": a.since.isoformat() if a.since else None,
            }
            for a in data.active_alerts
        ],
        "highest_urgency": urgency,
        "highest_urgency_label": urgency_label(urgency, language),
        "message": "; ".join(describe(n, language)["title"] for n in names) or None,
    }


@dataclass(frozen=True, kw_only=True)
class E64SensorDescription(SensorEntityDescription):
    """Describe a sensor."""

    value_fn: Callable[[GrinderData], Value]
    attrs_fn: Callable[[GrinderData], dict[str, Any] | None] = lambda _: None
    # Attributes that need Home Assistant's language (texts for the user).
    attrs_lang_fn: Callable[[GrinderData, str], dict[str, Any] | None] | None = None


def _grind(fn: Callable[[Any], Value]) -> Callable[[GrinderData], Value]:
    return lambda d: fn(d.last_grind) if d.last_grind else None


def _brew(fn: Callable[[Any], Value]) -> Callable[[GrinderData], Value]:
    return lambda d: fn(d.last_brew) if d.last_brew else None


def _recipe(fn: Callable[[Any], Value]) -> Callable[[GrinderData], Value]:
    return lambda d: fn(d.selected_recipe) if d.selected_recipe else None


def _target_attrs(target: Any) -> dict[str, Any]:
    if target is None:
        return {}
    return {
        "target_mode": target.mode,
        "target_dose_g": target.dose_g,
        "target_coarseness": target.coarseness,
        "target_yield_g": target.brew_weight_g,
        "target_brew_time_s": target.brew_time_s,
    }


def _grind_attrs(d: GrinderData) -> dict[str, Any] | None:
    g = d.last_grind
    if g is None:
        return None
    return {
        "successful": g.successful,
        "trigger": g.trigger,
        "recipe": d.segment_label(g.segment_key),
        "recipe_index": g.recipe_index,
        "recipe_type": g.recipe_type,
        "grind_by_sync": g.gbs_enabled,
        "dose_deviation_g": g.dose_deviation_g,
        **_target_attrs(g.target),
    }


def _shot_attrs(d: GrinderData) -> dict[str, Any] | None:
    b = d.last_brew
    if b is None:
        return None
    return {
        "recipe": d.segment_label(b.segment_key),
        "recipe_index": b.recipe_index,
        "dose_g": b.dose_g,
        "target_yield_g": b.target_yield_g,
        "yield_deviation_g": b.yield_deviation_g,
        "target_brew_time_s": b.target_time_s,
        "time_deviation_s": b.time_deviation_s,
        "valid": b.valid,
    }


def _recipe_attrs(d: GrinderData) -> dict[str, Any] | None:
    r = d.selected_recipe
    if r is None:
        return None
    return {
        "recipe_index": r.index,
        "recipe_segment": d.slot_segment.get(r.index),
        "mode": r.mode,
        "recipe_type": r.recipe_type,
        "dose_g": r.dose_g,
        "coarseness": r.coarseness,
        "target_brew_time_s": r.brew_time_s,
        "target_yield_g": r.brew_weight_g,
        "all_recipes": {
            idx: {
                "name": d.recipe_label(idx),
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
        suggested_display_precision=2,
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
    E64SensorDescription(
        key="last_grind_recipe",
        translation_key="last_grind_recipe",
        value_fn=lambda d: d.segment_label(d.last_grind.segment_key) if d.last_grind else None,
        attrs_fn=_grind_attrs,
    ),
    E64SensorDescription(
        key="last_grind_dose_deviation",
        translation_key="last_grind_dose_deviation",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=_grind(lambda g: g.dose_deviation_g),
    ),
    # Last shot (Sync Scale) - all values belong to this shot and its own grind,
    # even if a newer grind without shot data exists.
    E64SensorDescription(
        key="last_shot_recipe",
        translation_key="last_shot_recipe",
        value_fn=lambda d: d.segment_label(d.last_brew.segment_key) if d.last_brew else None,
    ),
    E64SensorDescription(
        key="last_shot_dose",
        translation_key="last_shot_dose",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=_brew(lambda b: b.dose_g),
    ),
    E64SensorDescription(
        key="last_shot_dose_deviation",
        translation_key="last_shot_dose_deviation",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=_brew(lambda b: b.dose_deviation_g),
    ),
    E64SensorDescription(
        key="last_shot_grind_duration",
        translation_key="last_shot_grind_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_brew(lambda b: b.grind_duration_s),
    ),
    E64SensorDescription(
        key="last_shot_disc_distance",
        translation_key="last_shot_disc_distance",
        native_unit_of_measurement=UNIT_MICROMETER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_brew(lambda b: b.disc_distance_um),
    ),
    E64SensorDescription(
        key="last_shot_time",
        translation_key="last_shot_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_brew(lambda b: b.grind_time),
        attrs_fn=_shot_attrs,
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
    E64SensorDescription(
        key="last_shot_yield_deviation",
        translation_key="last_shot_yield_deviation",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_brew(lambda b: b.yield_deviation_g),
    ),
    E64SensorDescription(
        key="last_shot_time_deviation",
        translation_key="last_shot_time_deviation",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=_brew(lambda b: b.time_deviation_s),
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
        value_fn=lambda d: d.recipe_label(d.selected_recipe_index),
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
        attrs_lang_fn=lambda d, lang: _alert_attrs(d, lang),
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
    data = entry.runtime_data.coordinator.data
    # One counter per recipe: every named recipe (all its segments, also across
    # slots) and every unnamed recipe a slot holds now. Old unnamed segments
    # have no own counter; they still count in the type counters.
    for group in data.recipe_groups():
        named = group not in data.segments
        if named or data.is_current(group):
            entities.append(E64RecipeGroupSensor(entry, group, named))
    entities.extend(E64RecipeTypeSensor(entry, rtype) for rtype in sorted(data.type_usage))
    optional: dict[str, SensorEntity | None] = {
        "cloud_recipes": E64CloudRecipesSensor(entry, entry.runtime_data.cloud)
        if entry.runtime_data.cloud is not None
        else None,
        "grind_by_sync": E64GbsSensor(entry, entry.runtime_data.gbs)
        if entry.runtime_data.gbs is not None
        else None,
    }
    registry = er.async_get(hass)
    for key, entity in optional.items():
        if entity is not None:
            entities.append(entity)
            continue
        # Feature switched off: drop its sensor instead of leaving it unavailable.
        unique_id = f"{entry.runtime_data.coordinator.device_identifier}_{key}"
        if entity_id := registry.async_get_entity_id("sensor", DOMAIN, unique_id):
            registry.async_remove(entity_id)
    _remove_stale_recipe_sensors(hass, entry, {e.unique_id for e in entities})
    async_add_entities(entities)


def _remove_stale_recipe_sensors(
    hass: HomeAssistant, entry: E64ConfigEntry, current: set[str | None]
) -> None:
    """Drop recipe counters that no longer exist.

    Naming segments replaces per-segment counters with per-name counters, and a
    renamed recipe gets a new counter. The old ones would stay "unavailable".
    """
    prefix = f"{entry.runtime_data.coordinator.device_identifier}_recipe_"
    registry = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            reg_entry.domain == "sensor"
            and reg_entry.unique_id.startswith(prefix)
            and reg_entry.unique_id not in current
        ):
            registry.async_remove(reg_entry.entity_id)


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
        description = self.entity_description
        if description.attrs_lang_fn is not None:
            return description.attrs_lang_fn(self.coordinator.data, self.hass.config.language)
        return description.attrs_fn(self.coordinator.data)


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


class E64RecipeGroupSensor(E64Entity, SensorEntity):
    """Successful grinds of one recipe (by name, or one unnamed segment).

    total_increasing, so Home Assistant keeps long-term statistics per recipe.
    """

    _attr_translation_key = "recipe_grinds"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, entry: E64ConfigEntry, group: str, named: bool) -> None:
        key = f"recipe_{slugify(group)}" if named else f"recipe_segment_{slugify(group)}"
        super().__init__(entry, key)
        self._group = group
        self._named = named
        data = self.coordinator.data
        label = group if named else (data.segment_label(group) or group)
        self._attr_translation_placeholders = {"name": label}

    def _segments(self) -> list[Any]:
        return self.coordinator.data.recipe_groups().get(self._group, [])

    @property
    def native_value(self) -> int:
        """Return the number of successful grinds with this recipe."""
        return sum(s.usage.total for s in self._segments())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Today's count, share and the segments that make up this recipe."""
        data = self.coordinator.data
        segments = self._segments()
        total = sum(s.usage.total for s in segments)
        return {
            "recipe": self._group if self._named else data.segment_label(self._group),
            "grinds_today": sum(s.usage.today for s in segments),
            "share_percent": round(100 * total / data.grinds_successful, 1)
            if data.grinds_successful
            else None,
            "current_slots": sorted(s.slot for s in segments if data.is_current(s.key)),
            "segments": [
                {
                    "slot": s.slot,
                    "recipe_type": s.recipe_type,
                    "mode": s.mode,
                    "from": s.first_time.date().isoformat() if s.first_time else None,
                    "to": None
                    if data.is_current(s.key)
                    else (s.last_time.date().isoformat() if s.last_time else None),
                    "grinds": s.usage.total,
                }
                for s in segments
            ],
        }


class E64RecipeTypeSensor(E64Entity, SensorEntity):
    """Successful grinds per recipe type (DoubleShot, SingleShot, ...)."""

    _attr_translation_key = "type_grinds"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, entry: E64ConfigEntry, recipe_type: str) -> None:
        super().__init__(entry, f"type_{slugify(recipe_type)}_grinds")
        self._type = recipe_type
        self._attr_translation_placeholders = {"type": type_label(recipe_type)}

    @property
    def native_value(self) -> int:
        """Return the number of successful grinds of this type."""
        usage = self.coordinator.data.type_usage.get(self._type)
        return usage.total if usage else 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Today's count and share."""
        data = self.coordinator.data
        usage = data.type_usage.get(self._type)
        total = usage.total if usage else 0
        return {
            "grinds_today": usage.today if usage else 0,
            "share_percent": round(100 * total / data.grinds_successful, 1)
            if data.grinds_successful
            else None,
        }


def _slot_attrs(slot: CloudSlot) -> dict[str, Any]:
    # The cloud counts slots from 0 like the grinder's selected slot; the
    # display and the rest of this integration count from 1.
    recipe = slot.recipe
    if recipe is None:
        return {"slot": slot.slot + 1, "name": None}
    return {
        "slot": slot.slot + 1,
        "name": recipe.name,
        "bean": recipe.bean,
        "type": recipe.recipe_type,
        "mode": recipe.mode,
        "dose_g": recipe.dose_g,
        "grind_time_s": recipe.grind_time_s,
        "coarseness": recipe.coarseness,
        "yield_g": recipe.yield_g,
        "brew_time_s": recipe.brew_time_s,
        "brew_ratio": recipe.brew_ratio,
    }


class E64CloudRecipesSensor(E64CloudEntity, SensorEntity):
    """Recipes on the grinder's slots according to the Mahlkönig Sync cloud.

    State: number of slots holding a cloud recipe. The slot list with names and
    targets is in the attributes. Read-only; nothing is written to the cloud.
    """

    _attr_translation_key = "cloud_recipes"
    _attr_icon = "mdi:cloud-outline"

    def __init__(self, entry: E64ConfigEntry, cloud: Any) -> None:
        super().__init__(entry, cloud, "cloud_recipes")

    @property
    def native_value(self) -> int | None:
        """Slots with a recipe."""
        data = self.coordinator.data
        if data is None:
            return None
        return sum(1 for s in data.slots if s.recipe is not None)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Slots and the number of recipes in the account."""
        data = self.coordinator.data
        if data is None:
            return None
        return {
            "slots": [_slot_attrs(s) for s in data.slots],
            "recipes_in_account": len(data.recipes),
            "cloud_device_name": data.device_name,
        }


GBS_STATES = ["not_connected", "ready", "running", "finishing"]


class E64GbsSensor(SensorEntity):
    """Grind-by-Sync with a scale in Home Assistant: state of the emulated machine.

    not_connected: the grinder does not poll (Xenia off or wrong address),
    ready: waiting for the rotary knob, running: shot is being measured,
    finishing: shot handed to the grinder. The last shot is in the attributes.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "grind_by_sync"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = GBS_STATES

    def __init__(self, entry: E64ConfigEntry, gbs: E64GrindBySync) -> None:
        self._gbs = gbs
        self._attr_unique_id = f"{entry.runtime_data.coordinator.device_identifier}_grind_by_sync"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        """Follow the machine."""
        self.async_on_remove(self._gbs.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> str:
        """Machine state."""
        machine = self._gbs.machine
        if not machine.connected:
            return "not_connected"
        phase = machine.phase
        return "ready" if phase == "idle" else phase

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Server, scale and the last shot handed to the grinder."""
        gbs = self._gbs
        shot = gbs.machine.last_shot
        detected = gbs.last_detected
        return {
            "server_running": gbs.server_running,
            "port": gbs.port,
            "weight_entity": gbs.weight_entity,
            "timer_entity": gbs.timer_entity,
            "target_weight_g": gbs.machine.target_weight_g,
            "other_requests": list(gbs.recent_requests)[:5],
            "last_shot_time": shot.reported_at.isoformat() if shot else None,
            "last_shot_duration_s": shot.duration_s if shot else None,
            "last_shot_weight_g": shot.weight_g if shot else None,
            "last_shot_aborted": shot.aborted if shot else None,
            "last_shot_accepted": shot.accepted_by_grinder if shot else None,
            "last_shot_ended_by": detected.ended_by if detected else None,
        }
