"""Repair flow: name a recipe after a slot was reconfigured on the grinder."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from .const import CONF_KNOWN_SEGMENTS, CONF_SEGMENT_NAMES
from .coordinator import E64ConfigEntry, segment_names_from_options
from .parser import suggest_name, type_label

CONF_NAME = "name"


class RecipeNameRepairFlow(RepairsFlow):
    """Ask for a new name or confirm an existing one for a new recipe segment."""

    def __init__(self, entry_id: str, segment_key: str) -> None:
        self._entry_id = entry_id
        self._segment_key = segment_key

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        """Show the new recipe and ask for its name."""
        entry: E64ConfigEntry | None = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or getattr(entry, "runtime_data", None) is None:
            return self.async_abort(reason="not_loaded")
        data = entry.runtime_data.coordinator.data
        segment = data.segments.get(self._segment_key)
        if segment is None:
            return self.async_abort(reason="segment_gone")

        if user_input is not None:
            names = segment_names_from_options(entry.options)
            name = (user_input.get(CONF_NAME) or "").strip()
            if name:
                names[self._segment_key] = name
            else:
                names.pop(self._segment_key, None)
            known = set(entry.options.get(CONF_KNOWN_SEGMENTS) or []) | {self._segment_key}
            self.hass.config_entries.async_update_entry(
                entry,
                options={
                    **entry.options,
                    CONF_SEGMENT_NAMES: names,
                    CONF_KNOWN_SEGMENTS: sorted(known),
                },
            )
            # Entities per recipe name are created at setup.
            self.hass.config_entries.async_schedule_reload(self._entry_id)
            return self.async_create_entry(data={})

        existing = sorted(set(segment_names_from_options(entry.options).values()))
        recipe = data.recipes.get(segment.slot)
        details = [type_label(segment.recipe_type), segment.mode or "?"]
        if recipe is not None and data.is_current(segment.key):
            if recipe.dose_g:
                details.append(f"{recipe.dose_g:g} g")
            details.append(f"Mahlgrad {recipe.coarseness}")
            if recipe.brew_weight_g:
                details.append(f"Ziel {recipe.brew_weight_g:g} g")
        if segment.icon:
            details.append(f"Symbol {segment.icon}")

        schema = vol.Schema(
            {
                vol.Optional(CONF_NAME): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=existing,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        sort=True,
                    )
                )
            }
        )
        suggestion = suggest_name(data, segment)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_NAME: suggestion} if suggestion else {}
            ),
            description_placeholders={
                "slot": str(segment.slot) if segment.slot else "-",
                "recipe": ", ".join(details),
                "suggestion": suggestion or "-",
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Create the repair flow for a recipe-change issue."""
    assert data is not None
    return RecipeNameRepairFlow(str(data["entry_id"]), str(data["segment"]))
