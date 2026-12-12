"""Read the SQLite database exported by a Mahlkönig E64 WS grinder.

This module has no Home Assistant dependency so it can be tested on its own.

Security note: the grinder database contains secrets (for example the Wi-Fi
password in the ``settings`` table). Only the whitelisted settings below are
ever read; nothing else from ``settings`` leaves this module.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime

SQLITE_MAGIC = b"SQLite format 3\x00"

# Settings that are safe to expose. Never add keys that may hold secrets.
_SAFE_SETTINGS = (
    "Grinding.SelectedRecipeIndex",
    "Standby.ActivationTimeSec",
    "Gbs.State.EffectiveGrindSizePrediction",
)


class DatabaseError(Exception):
    """Raised when the downloaded file is not a usable grinder database."""


@dataclass(slots=True)
class Grind:
    """One grinding event."""

    grind_id: int
    time: datetime | None
    recipe_index: int | None
    recipe_type: str | None
    weight_g: float
    duration_s: float
    disc_distance_um: float
    successful: bool
    trigger: str | None
    gbs_enabled: bool


@dataclass(slots=True)
class Brew:
    """One shot reported by the Sync Scale, linked to its grind."""

    brew_id: int
    time: datetime | None
    yield_g: float
    duration_s: float
    dose_g: float | None
    ratio: float | None
    valid: bool


@dataclass(slots=True)
class Recipe:
    """A recipe slot on the grinder."""

    index: int
    active: bool
    mode: str | None
    recipe_type: str | None
    dose_g: float | None
    coarseness: int
    brew_time_s: float | None
    brew_weight_g: float | None


@dataclass(slots=True)
class Alert:
    """An alert that is currently active on the grinder."""

    alert_id: int
    name: str
    since: datetime | None


@dataclass(slots=True)
class GrinderData:
    """Everything the integration exposes."""

    last_grind: Grind | None = None
    last_brew: Brew | None = None
    grinds_total: int = 0
    grinds_successful: int = 0
    grinds_since: int = 0
    brews_total: int = 0
    brews_since: int = 0
    total_ground_kg: float = 0.0
    selected_recipe_index: int | None = None
    recipes: dict[int, Recipe] = field(default_factory=dict)
    active_alerts: list[Alert] = field(default_factory=list)
    standby_after_s: int | None = None
    predicted_grind_size_um: float | None = None

    @property
    def selected_recipe(self) -> Recipe | None:
        """Return the recipe currently selected on the grinder."""
        if self.selected_recipe_index is None:
            return None
        return self.recipes.get(self.selected_recipe_index)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _to_text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _mg_to_g(value: int | None) -> float | None:
    if value is None:
        return None
    return round(value / 1000, 2)


def _ms_to_s(value: int | None) -> float | None:
    if value is None:
        return None
    return round(value / 1000, 1)


def parse_database(raw: bytes, since: datetime | None = None) -> GrinderData:
    """Parse a downloaded grinder database.

    ``since`` (timezone aware) is used for the "today" counters.
    """
    if not raw.startswith(SQLITE_MAGIC):
        raise DatabaseError("Downloaded file is not an SQLite database")

    # Parsed purely in memory: the file holds secrets and should never be
    # written to the Home Assistant host's disk.
    buf = bytearray(raw)
    # The grinder uses WAL mode (header bytes 18/19 == 2), which an in-memory
    # database cannot open. Switch the copy to rollback-journal mode.
    if buf[18] == 2 and buf[19] == 2:
        buf[18] = buf[19] = 1
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(bytes(buf))
        conn.execute("PRAGMA query_only = ON")
        conn.row_factory = sqlite3.Row
        # Fails here if the copy was taken while the grinder was writing.
        check = conn.execute("PRAGMA quick_check").fetchone()
        if check is None or check[0] != "ok":
            raise DatabaseError("Database integrity check failed")
        return _read(conn, since)
    except sqlite3.DatabaseError as err:
        raise DatabaseError(str(err)) from err
    finally:
        conn.close()


def _read(conn: sqlite3.Connection, since: datetime | None) -> GrinderData:
    data = GrinderData()

    recipe_types = {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT recipe_type_id, recipe_type_name FROM recipe_types"
        )
    }
    recipe_modes = {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT recipe_mode_id, recipe_mode_name FROM recipe_modes"
        )
    }
    triggers = {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT grind_trigger_id, grind_trigger_name FROM grind_trigger_modes"
        )
    }

    # Recipes
    for row in conn.execute(
        """
        SELECT e.recipe_index, e.recipe_active, d.recipe_mode_id, d.recipe_type_id,
               d.recipe_amount, d.recipe_coarseness, d.recipe_brew_time,
               d.recipe_brew_weight
        FROM recipe_entries e JOIN recipe_data d USING (recipe_data_id)
        ORDER BY e.recipe_index
        """
    ):
        data.recipes[row["recipe_index"]] = Recipe(
            index=row["recipe_index"],
            active=bool(row["recipe_active"]),
            mode=recipe_modes.get(row["recipe_mode_id"]),
            recipe_type=recipe_types.get(row["recipe_type_id"]),
            dose_g=_mg_to_g(row["recipe_amount"]),
            coarseness=row["recipe_coarseness"],
            brew_time_s=_ms_to_s(row["recipe_brew_time"]),
            brew_weight_g=_mg_to_g(row["recipe_brew_weight"]),
        )

    # Grinds
    def make_grind(row: sqlite3.Row) -> Grind:
        recipe = data.recipes.get(row["recipe_index"])
        return Grind(
            grind_id=row["grind_id"],
            time=_parse_time(row["grind_date_time"]),
            recipe_index=row["recipe_index"],
            recipe_type=recipe.recipe_type if recipe else None,
            weight_g=_mg_to_g(row["grind_weight"]) or 0.0,
            duration_s=_ms_to_s(row["grind_duration"]) or 0.0,
            disc_distance_um=round(row["grind_ddd"] / 10, 1),
            successful=bool(row["grind_successfull"]),
            trigger=triggers.get(row["grind_trigger_id"]),
            gbs_enabled=bool(row["recipe_gbs_enabled"]),
        )

    grind_columns = (
        "grind_id, grind_date_time, recipe_index, grind_ddd, grind_duration, "
        "grind_weight, grind_successfull, grind_trigger_id, recipe_gbs_enabled"
    )
    row = conn.execute(
        f"SELECT {grind_columns} FROM grind_log ORDER BY grind_id DESC LIMIT 1"  # noqa: S608
    ).fetchone()
    if row is not None:
        data.last_grind = make_grind(row)

    totals = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(grind_successfull), 0), "
        "COALESCE(SUM(grind_weight), 0) FROM grind_log"
    ).fetchone()
    data.grinds_total = totals[0]
    data.grinds_successful = totals[1]
    data.total_ground_kg = round(totals[2] / 1_000_000, 3)

    # Brews (no own timestamp: use the linked grind's time)
    row = conn.execute(
        """
        SELECT b.brew_id, b.brew_duration, b.brew_mass, b.brew_validity,
               g.grind_date_time, g.grind_weight
        FROM brew_events b LEFT JOIN grind_log g ON g.grind_id = b.grind_id
        ORDER BY b.brew_id DESC LIMIT 1
        """
    ).fetchone()
    if row is not None:
        yield_g = _mg_to_g(row["brew_mass"]) or 0.0
        dose_g = _mg_to_g(row["grind_weight"]) or None
        data.last_brew = Brew(
            brew_id=row["brew_id"],
            time=_parse_time(row["grind_date_time"]),
            yield_g=yield_g,
            duration_s=_ms_to_s(row["brew_duration"]) or 0.0,
            dose_g=dose_g,
            ratio=round(yield_g / dose_g, 2) if dose_g else None,
            valid=bool(row["brew_validity"]),
        )
    data.brews_total = conn.execute("SELECT COUNT(*) FROM brew_events").fetchone()[0]

    if since is not None:
        since_utc = since.astimezone(UTC)
        for grind_time_raw, has_brew in conn.execute(
            """
            SELECT g.grind_date_time,
                   EXISTS (SELECT 1 FROM brew_events b WHERE b.grind_id = g.grind_id)
            FROM grind_log g WHERE g.grind_successfull = 1
            """
        ):
            grind_time = _parse_time(grind_time_raw)
            if grind_time is not None and grind_time >= since_utc:
                data.grinds_since += 1
                if has_brew:
                    data.brews_since += 1

    # Active alerts: an alert row with alert_active = 1 is cleared by a later
    # row whose alert_related_id points to it.
    for row in conn.execute(
        """
        SELECT a.alert_id, t.alert_type_name, a.alert_date_time
        FROM alert_log a JOIN alert_types t USING (alert_type_id)
        WHERE a.alert_active = 1
          AND NOT EXISTS (
              SELECT 1 FROM alert_log c WHERE c.alert_related_id = a.alert_id
          )
        ORDER BY a.alert_id
        """
    ):
        data.active_alerts.append(
            Alert(
                alert_id=row["alert_id"],
                name=row["alert_type_name"],
                since=_parse_time(row["alert_date_time"]),
            )
        )

    # Whitelisted settings only
    placeholders = ",".join("?" * len(_SAFE_SETTINGS))
    settings = {
        key: _to_text(value)
        for key, value in conn.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",  # noqa: S608
            _SAFE_SETTINGS,
        )
    }
    if (value := settings.get("Grinding.SelectedRecipeIndex")) and value.isdigit():
        data.selected_recipe_index = int(value)
    if (value := settings.get("Standby.ActivationTimeSec")) and value.isdigit():
        data.standby_after_s = int(value)
    if value := settings.get("Gbs.State.EffectiveGrindSizePrediction"):
        try:
            size = json.loads(value).get("grindSizeUm")
        except (ValueError, AttributeError):
            size = None
        if isinstance(size, (int, float)):
            data.predicted_grind_size_um = round(float(size), 1)

    return data
