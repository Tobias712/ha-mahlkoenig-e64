"""Read the SQLite database exported by a Mahlkönig E64 WS grinder.

This module has no Home Assistant dependency so it can be tested on its own.

Security note: the grinder database contains secrets (for example the Wi-Fi
password in the ``settings`` table). Only the whitelisted settings below are
ever read, and the file is parsed in memory only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
import json
import sqlite3

SQLITE_MAGIC = b"SQLite format 3\x00"

# Settings that are safe to expose. Never add keys that may hold secrets.
_SAFE_SETTINGS = (
    "Version",
    "Grinding.SelectedRecipeIndex",
    "Standby.ActivationTimeSec",
    "Gbs.State.EffectiveGrindSizePrediction",
)

# Tables and columns the integration relies on.
REQUIRED_COLUMNS: dict[str, frozenset[str]] = {
    "grind_log": frozenset(
        {
            "grind_id",
            "grind_date_time",
            "recipe_index",
            "recipe_data_id",
            "grind_ddd",
            "grind_duration",
            "grind_weight",
            "grind_successfull",
            "grind_trigger_id",
            "recipe_gbs_enabled",
        }
    ),
    "brew_events": frozenset(
        {"brew_id", "brew_duration", "brew_mass", "brew_validity", "grind_id"}
    ),
    "recipe_entries": frozenset({"recipe_index", "recipe_data_id", "recipe_active"}),
    "recipe_data": frozenset(
        {
            "recipe_data_id",
            "recipe_mode_id",
            "recipe_type_id",
            "recipe_amount",
            "recipe_coarseness",
            "recipe_brew_time",
            "recipe_brew_weight",
        }
    ),
    "recipe_types": frozenset({"recipe_type_id", "recipe_type_name"}),
    "recipe_modes": frozenset({"recipe_mode_id", "recipe_mode_name"}),
    "grind_trigger_modes": frozenset({"grind_trigger_id", "grind_trigger_name"}),
    "alert_log": frozenset(
        {"alert_id", "alert_type_id", "alert_date_time", "alert_active", "alert_related_id"}
    ),
    "alert_types": frozenset({"alert_type_id", "alert_type_name"}),
    "settings": frozenset({"key", "value"}),
}

RECENT_LIMIT = 25


class DatabaseError(Exception):
    """The downloaded file is not a usable grinder database."""


class SchemaError(DatabaseError):
    """The database lacks tables or columns this integration needs."""


@dataclass(slots=True)
class RecipeTarget:
    """Target values of the recipe version that was active for a grind.

    The grinder stores a new ``recipe_data`` row whenever a recipe changes
    (also by Grind-by-Sync), and every grind points to the version it used.
    """

    mode: str | None
    recipe_type: str | None
    dose_g: float | None
    coarseness: int | None
    brew_time_s: float | None
    brew_weight_g: float | None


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
    target: RecipeTarget | None = None

    @property
    def dose_deviation_g(self) -> float | None:
        """Ground weight minus target dose (grind-by-weight recipes only)."""
        t = self.target
        if not self.successful or t is None or t.mode != "ByWeight" or not t.dose_g:
            return None
        return round(self.weight_g - t.dose_g, 2)


@dataclass(slots=True)
class Brew:
    """One shot reported by the Sync Scale, linked to its grind.

    Shots carry no timestamp of their own; ``grind_time`` is the time of the
    grind that belongs to the shot.
    """

    brew_id: int
    grind_id: int
    grind_time: datetime | None
    yield_g: float
    duration_s: float
    dose_g: float | None
    ratio: float | None
    valid: bool
    recipe_index: int | None = None
    target_yield_g: float | None = None
    target_time_s: float | None = None

    @property
    def yield_deviation_g(self) -> float | None:
        """Yield minus the recipe's target yield."""
        if self.target_yield_g is None:
            return None
        return round(self.yield_g - self.target_yield_g, 1)

    @property
    def time_deviation_s(self) -> float | None:
        """Brew time minus the recipe's target time."""
        if self.target_time_s is None:
            return None
        return round(self.duration_s - self.target_time_s, 1)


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
class RecipeUsage:
    """How often a recipe slot was used for successful grinds."""

    total: int = 0
    today: int = 0


@dataclass(slots=True)
class Alert:
    """An alert that is currently active on the grinder."""

    alert_id: int
    name: str
    since: datetime | None


@dataclass(slots=True)
class GrinderData:
    """Everything the integration exposes."""

    schema_version: int | None = None
    recent_grinds: list[Grind] = field(default_factory=list)  # oldest first
    recent_brews: list[Brew] = field(default_factory=list)  # oldest first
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
    recipe_usage: dict[int, RecipeUsage] = field(default_factory=dict)
    # Successful grinds the grinder stored without a recipe slot (seen with
    # portafilter detection); counted separately so the statistics add up.
    usage_without_slot: RecipeUsage = field(default_factory=RecipeUsage)
    # Names chosen by the user (the grinder stores none); filled in by the
    # integration from its options, not by the parser.
    recipe_names: dict[int, str] = field(default_factory=dict)

    def recipe_label(self, index: int | None) -> str | None:
        """User name of a recipe slot, or e.g. "Rezept 2 · DoubleShot"."""
        if index is None:
            return None
        if name := self.recipe_names.get(index):
            return name
        recipe = self.recipes.get(index)
        if recipe and recipe.recipe_type:
            return f"Rezept {index} · {recipe.recipe_type}"
        return f"Rezept {index}"

    @property
    def last_grind(self) -> Grind | None:
        """Most recent grind."""
        return self.recent_grinds[-1] if self.recent_grinds else None

    @property
    def last_brew(self) -> Brew | None:
        """Most recent shot."""
        return self.recent_brews[-1] if self.recent_brews else None

    @property
    def selected_recipe(self) -> Recipe | None:
        """Recipe currently selected on the grinder."""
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

    ``since`` (timezone aware) is the start of the period for the "today"
    counters.
    """
    if len(raw) < 100 or not raw.startswith(SQLITE_MAGIC):
        raise DatabaseError("Downloaded file is not an SQLite database")

    buf = bytearray(raw)
    # The grinder uses WAL mode (header bytes 18/19 == 2), which an in-memory
    # database cannot open. Switch the in-memory copy to rollback-journal mode.
    if buf[18] == 2 and buf[19] == 2:
        buf[18] = buf[19] = 1

    # Parsed purely in memory: the file holds secrets and should never be
    # written to the Home Assistant host's disk.
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(bytes(buf))
        conn.execute("PRAGMA query_only = ON")
        conn.row_factory = sqlite3.Row
        # Fails if the copy was taken while the grinder was writing.
        check = conn.execute("PRAGMA quick_check").fetchone()
        if check is None or check[0] != "ok":
            raise DatabaseError("Database integrity check failed")
        check_schema(conn)
        return _read(conn, since)
    except sqlite3.DatabaseError as err:
        raise DatabaseError(str(err)) from err
    finally:
        conn.close()


def check_schema(conn: sqlite3.Connection) -> None:
    """Raise SchemaError if required tables or columns are missing."""
    missing: list[str] = []
    for table, columns in REQUIRED_COLUMNS.items():
        present = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
        if not present:
            missing.append(table)
            continue
        missing.extend(f"{table}.{col}" for col in sorted(columns - present))
    if missing:
        raise SchemaError("Missing in grinder database: " + ", ".join(missing))


def _lookup(conn: sqlite3.Connection, sql: str) -> dict[int, str]:
    return {row[0]: row[1] for row in conn.execute(sql)}


def _read(conn: sqlite3.Connection, since: datetime | None) -> GrinderData:
    data = GrinderData()

    recipe_types = _lookup(conn, "SELECT recipe_type_id, recipe_type_name FROM recipe_types")
    recipe_modes = _lookup(conn, "SELECT recipe_mode_id, recipe_mode_name FROM recipe_modes")
    triggers = _lookup(conn, "SELECT grind_trigger_id, grind_trigger_name FROM grind_trigger_modes")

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

    # Recent grinds
    rows = conn.execute(
        """
        SELECT g.grind_id, g.grind_date_time, g.recipe_index, g.grind_ddd, g.grind_duration,
               g.grind_weight, g.grind_successfull, g.grind_trigger_id, g.recipe_gbs_enabled,
               d.recipe_data_id AS d_id, d.recipe_mode_id, d.recipe_type_id, d.recipe_amount,
               d.recipe_coarseness, d.recipe_brew_time, d.recipe_brew_weight
        FROM grind_log g LEFT JOIN recipe_data d ON d.recipe_data_id = g.recipe_data_id
        ORDER BY g.grind_id DESC LIMIT ?
        """,
        (RECENT_LIMIT,),
    ).fetchall()
    for row in reversed(rows):
        recipe = data.recipes.get(row["recipe_index"])
        target = (
            RecipeTarget(
                mode=recipe_modes.get(row["recipe_mode_id"]),
                recipe_type=recipe_types.get(row["recipe_type_id"]),
                dose_g=_mg_to_g(row["recipe_amount"]),
                coarseness=row["recipe_coarseness"],
                brew_time_s=_ms_to_s(row["recipe_brew_time"]),
                brew_weight_g=_mg_to_g(row["recipe_brew_weight"]),
            )
            if row["d_id"] is not None
            else None
        )
        data.recent_grinds.append(
            Grind(
                grind_id=row["grind_id"],
                time=_parse_time(row["grind_date_time"]),
                recipe_index=row["recipe_index"],
                recipe_type=(target.recipe_type if target else None)
                or (recipe.recipe_type if recipe else None),
                weight_g=_mg_to_g(row["grind_weight"]) or 0.0,
                duration_s=_ms_to_s(row["grind_duration"]) or 0.0,
                disc_distance_um=round((row["grind_ddd"] or 0) / 10, 1),
                successful=bool(row["grind_successfull"]),
                trigger=triggers.get(row["grind_trigger_id"]),
                gbs_enabled=bool(row["recipe_gbs_enabled"]),
                target=target,
            )
        )

    totals = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(grind_successfull), 0), "
        "COALESCE(SUM(grind_weight), 0) FROM grind_log"
    ).fetchone()
    data.grinds_total = totals[0]
    data.grinds_successful = totals[1]
    data.total_ground_kg = round(totals[2] / 1_000_000, 3)

    # Recent shots
    rows = conn.execute(
        """
        SELECT b.brew_id, b.grind_id, b.brew_duration, b.brew_mass, b.brew_validity,
               g.grind_date_time, g.grind_weight, g.recipe_index,
               d.recipe_brew_time, d.recipe_brew_weight
        FROM brew_events b
        LEFT JOIN grind_log g ON g.grind_id = b.grind_id
        LEFT JOIN recipe_data d ON d.recipe_data_id = g.recipe_data_id
        ORDER BY b.brew_id DESC LIMIT ?
        """,
        (RECENT_LIMIT,),
    ).fetchall()
    for row in reversed(rows):
        yield_g = _mg_to_g(row["brew_mass"]) or 0.0
        dose_g = _mg_to_g(row["grind_weight"]) or None
        data.recent_brews.append(
            Brew(
                brew_id=row["brew_id"],
                grind_id=row["grind_id"],
                grind_time=_parse_time(row["grind_date_time"]),
                yield_g=yield_g,
                duration_s=_ms_to_s(row["brew_duration"]) or 0.0,
                dose_g=dose_g,
                ratio=round(yield_g / dose_g, 2) if dose_g else None,
                valid=bool(row["brew_validity"]),
                recipe_index=row["recipe_index"],
                target_yield_g=_mg_to_g(row["recipe_brew_weight"]),
                target_time_s=_ms_to_s(row["recipe_brew_time"]),
            )
        )
    data.brews_total = conn.execute("SELECT COUNT(*) FROM brew_events").fetchone()[0]

    since_utc = since.astimezone(UTC) if since is not None else None
    for index in data.recipes:
        data.recipe_usage[index] = RecipeUsage()
    for recipe_index, grind_time_raw, has_brew in conn.execute(
        """
        SELECT g.recipe_index, g.grind_date_time,
               EXISTS (SELECT 1 FROM brew_events b WHERE b.grind_id = g.grind_id)
        FROM grind_log g WHERE g.grind_successfull = 1
        """
    ):
        usage = (
            data.recipe_usage.setdefault(recipe_index, RecipeUsage())
            if recipe_index is not None
            else data.usage_without_slot
        )
        usage.total += 1
        grind_time = _parse_time(grind_time_raw)
        if since_utc is not None and grind_time is not None and grind_time >= since_utc:
            data.grinds_since += 1
            if has_brew:
                data.brews_since += 1
            usage.today += 1

    # Active alerts: a row with alert_active = 1 is cleared by a later row whose
    # alert_related_id points to it.
    for row in conn.execute(
        """
        SELECT a.alert_id, t.alert_type_name, a.alert_date_time
        FROM alert_log a JOIN alert_types t USING (alert_type_id)
        WHERE a.alert_active = 1
          AND NOT EXISTS (SELECT 1 FROM alert_log c WHERE c.alert_related_id = a.alert_id)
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
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
            _SAFE_SETTINGS,
        )
    }
    if (value := settings.get("Version")) and value.isdigit():
        data.schema_version = int(value)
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
