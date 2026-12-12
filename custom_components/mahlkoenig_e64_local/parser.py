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
from typing import Any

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
            "recipe_icon_id",
        }
    ),
    "recipe_types": frozenset({"recipe_type_id", "recipe_type_name"}),
    "recipe_icons": frozenset({"recipe_icon_id", "recipe_icon_name"}),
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
    segment_key: str | None = None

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
    segment_key: str | None = None
    # From the grind that belongs to this shot
    target_dose_g: float | None = None
    grind_duration_s: float | None = None
    disc_distance_um: float | None = None

    @property
    def dose_deviation_g(self) -> float | None:
        """In minus the recipe's target dose."""
        if self.dose_g is None or self.target_dose_g is None:
            return None
        return round(self.dose_g - self.target_dose_g, 2)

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
    data_id: int | None = None
    icon: str | None = None


@dataclass(slots=True)
class RecipeUsage:
    """How often a recipe slot was used for successful grinds."""

    total: int = 0
    today: int = 0


def type_label(recipe_type: str | None) -> str:
    """Short display name of a recipe type: "DoubleShot" -> "Double"."""
    if not recipe_type:
        return "?"
    return (
        recipe_type[:-4] if recipe_type.endswith("Shot") and len(recipe_type) > 4 else recipe_type
    )


@dataclass(slots=True)
class HistoryPoint:
    """One successful grind of the whole history, with its shot if there was one."""

    time: datetime
    segment_key: str | None
    recipe_type: str | None
    dose_g: float | None
    disc_distance_um: float | None
    yield_g: float | None = None
    shot_time_s: float | None = None
    target_yield_g: float | None = None
    shot_valid: bool = True  # as marked by the scale

    @property
    def ratio(self) -> float | None:
        """Out / In."""
        if self.yield_g and self.dose_g:
            return round(self.yield_g / self.dose_g, 2)
        return None


@dataclass(slots=True)
class RecipeSegment:
    """A period in which a recipe slot held one recipe.

    The grinder only knows slots 1-6, so a slot that is reconfigured holds a
    different recipe afterwards. A new segment starts whenever the recipe's
    type, mode or icon changes; dose, grind setting and targets change all the
    time (fine-tuning, Grind-by-Sync) and do not start a new segment.
    ``key`` ("<slot>:<first recipe_data_id>") stays stable as the database grows.
    Slot 0 collects grinds the grinder stored without a slot.
    """

    key: str
    slot: int
    recipe_type: str | None
    mode: str | None
    icon: str | None
    first_time: datetime | None = None
    last_time: datetime | None = None
    usage: RecipeUsage = field(default_factory=RecipeUsage)

    def default_label(self, current: bool) -> str:
        """E.g. "Platz 1 · Double (bis 29.11.2026)"."""
        place = f"Platz {self.slot}" if self.slot else "Ohne Platz"
        label = f"{place} · {type_label(self.recipe_type)}"
        if not current and self.last_time is not None:
            label += f" (bis {self.last_time:%d.%m.%Y})"
        return label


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
    segments: dict[str, RecipeSegment] = field(default_factory=dict)  # oldest first
    slot_segment: dict[int, str] = field(default_factory=dict)  # current segment per slot
    type_usage: dict[str, RecipeUsage] = field(default_factory=dict)
    # Names chosen by the user per segment (the grinder stores none); filled in
    # by the integration from its options, not by the parser.
    segment_names: dict[str, str] = field(default_factory=dict)
    # Every successful grind, oldest first (for the long-term statistics)
    history: list[HistoryPoint] = field(default_factory=list)

    def is_current(self, key: str) -> bool:
        """True if the segment is what its slot holds now."""
        segment = self.segments.get(key)
        return segment is not None and self.slot_segment.get(segment.slot) == key

    def segment_label(self, key: str | None) -> str | None:
        """User name of a segment, or its default label."""
        if key is None:
            return None
        if name := self.segment_names.get(key):
            return name
        segment = self.segments.get(key)
        return segment.default_label(self.is_current(key)) if segment else None

    def recipe_label(self, slot: int | None) -> str | None:
        """Label of the recipe a slot holds now."""
        if slot is None:
            return None
        if key := self.slot_segment.get(slot):
            return self.segment_label(key)
        return f"Platz {slot}"

    def recipe_groups(self) -> dict[str, list[RecipeSegment]]:
        """Segments grouped by recipe: by name if named, otherwise by segment.

        Segments with the same name (e.g. a recipe that moved to another slot)
        form one group, so statistics follow the recipe, not the slot.
        """
        groups: dict[str, list[RecipeSegment]] = {}
        for key, segment in self.segments.items():
            group = self.segment_names.get(key) or key
            groups.setdefault(group, []).append(segment)
        return groups

    @property
    def last_grind(self) -> Grind | None:
        """Most recent grind."""
        return self.recent_grinds[-1] if self.recent_grinds else None

    @property
    def last_brew(self) -> Brew | None:
        """Most recent shot."""
        return self.recent_brews[-1] if self.recent_brews else None

    @property
    def shot_pending(self) -> bool:
        """True if the newest successful grind still waits for its shot data.

        The Sync Scale reports a shot only after it ended, so a grind can be
        newer than the last shot for a while. Shot data practically only
        arrive for recipes with Grind-by-Sync (real database: 105 of 139
        grinds with it, 2 of 47 without), so grinds without it wait for none.
        """
        grind = next((g for g in reversed(self.recent_grinds) if g.successful), None)
        if grind is None or grind.time is None or not grind.gbs_enabled:
            return False
        brew = self.last_brew
        if brew is None or brew.grind_time is None:
            return True
        return grind.time > brew.grind_time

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


def _read_segments(
    conn: sqlite3.Connection,
    data: GrinderData,
    since: datetime | None,
    recipe_types: dict[int, str],
    recipe_modes: dict[int, str],
    icons: dict[int, str],
    recipe_signatures: dict[int, tuple[Any, Any, Any]],
) -> dict[int, str]:
    """Split each slot's history into recipe segments and count usage.

    Also fills the "today" counters. Returns grind_id -> segment key.
    """
    since_utc = since.astimezone(UTC) if since is not None else None
    current_sig: dict[int, tuple[Any, Any, Any] | None] = {}
    grind_segment: dict[int, str] = {}

    def new_segment(slot: int, first_id: int, sig: tuple[Any, Any, Any] | None) -> str:
        key = f"{slot}:{first_id}"
        if key in data.segments:  # practically impossible, but keep keys unique
            key = f"{key}-{len(data.segments)}"
        data.segments[key] = RecipeSegment(
            key=key,
            slot=slot,
            recipe_type=recipe_types.get(sig[0]) if sig else None,
            mode=recipe_modes.get(sig[1]) if sig else None,
            icon=icons.get(sig[2]) if sig else None,
        )
        data.slot_segment[slot] = key
        current_sig[slot] = sig
        return key

    for row in conn.execute(
        """
        SELECT g.grind_id, g.recipe_index, g.grind_date_time, g.grind_successfull,
               g.recipe_data_id, d.recipe_type_id, d.recipe_mode_id, d.recipe_icon_id,
               EXISTS (SELECT 1 FROM brew_events b WHERE b.grind_id = g.grind_id) AS has_brew
        FROM grind_log g LEFT JOIN recipe_data d ON d.recipe_data_id = g.recipe_data_id
        ORDER BY g.grind_id
        """
    ):
        slot = row["recipe_index"] or 0
        sig = (
            (row["recipe_type_id"], row["recipe_mode_id"], row["recipe_icon_id"])
            if row["recipe_type_id"] is not None
            else None
        )
        key = data.slot_segment.get(slot)
        if key is None or (sig is not None and current_sig.get(slot) not in (None, sig)):
            first_id = row["recipe_data_id"] if row["recipe_data_id"] is not None else 0
            key = new_segment(slot, first_id, sig)
        elif sig is not None and current_sig.get(slot) is None:
            # First grind with a known recipe in a segment that started without one
            current_sig[slot] = sig
            segment = data.segments[key]
            segment.recipe_type = recipe_types.get(sig[0])
            segment.mode = recipe_modes.get(sig[1])
            segment.icon = icons.get(sig[2])
        segment = data.segments[key]
        grind_segment[row["grind_id"]] = key

        grind_time = _parse_time(row["grind_date_time"])
        if grind_time is not None:
            segment.first_time = segment.first_time or grind_time
            segment.last_time = grind_time
        if not row["grind_successfull"]:
            continue
        type_usage = data.type_usage.setdefault(segment.recipe_type or "?", RecipeUsage())
        segment.usage.total += 1
        type_usage.total += 1
        if since_utc is not None and grind_time is not None and grind_time >= since_utc:
            data.grinds_since += 1
            segment.usage.today += 1
            type_usage.today += 1
            if row["has_brew"]:
                data.brews_since += 1

    # A slot reconfigured on the grinder but not used yet: start its segment now
    # so the user can name it right away.
    for slot, recipe in data.recipes.items():
        sig = recipe_signatures.get(slot)
        if not recipe.active or sig is None or recipe.data_id is None:
            continue
        if slot not in data.slot_segment:
            new_segment(slot, recipe.data_id, sig)
        elif current_sig.get(slot) is None:
            current_sig[slot] = sig
        elif current_sig[slot] != sig:
            new_segment(slot, recipe.data_id, sig)

    return grind_segment


def _read(conn: sqlite3.Connection, since: datetime | None) -> GrinderData:
    data = GrinderData()

    recipe_types = _lookup(conn, "SELECT recipe_type_id, recipe_type_name FROM recipe_types")
    recipe_modes = _lookup(conn, "SELECT recipe_mode_id, recipe_mode_name FROM recipe_modes")
    triggers = _lookup(conn, "SELECT grind_trigger_id, grind_trigger_name FROM grind_trigger_modes")
    icons = _lookup(conn, "SELECT recipe_icon_id, recipe_icon_name FROM recipe_icons")
    recipe_signatures: dict[int, tuple[Any, Any, Any]] = {}

    # Recipes
    for row in conn.execute(
        """
        SELECT e.recipe_index, e.recipe_active, d.recipe_mode_id, d.recipe_type_id,
               d.recipe_amount, d.recipe_coarseness, d.recipe_brew_time,
               d.recipe_brew_weight, d.recipe_data_id, d.recipe_icon_id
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
            data_id=row["recipe_data_id"],
            icon=icons.get(row["recipe_icon_id"]),
        )
        recipe_signatures[row["recipe_index"]] = (
            row["recipe_type_id"],
            row["recipe_mode_id"],
            row["recipe_icon_id"],
        )

    grind_segment = _read_segments(
        conn, data, since, recipe_types, recipe_modes, icons, recipe_signatures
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
                segment_key=grind_segment.get(row["grind_id"]),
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
               g.grind_date_time, g.grind_weight, g.recipe_index, g.grind_duration,
               g.grind_ddd, d.recipe_brew_time, d.recipe_brew_weight, d.recipe_amount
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
                segment_key=grind_segment.get(row["grind_id"]),
                target_dose_g=_mg_to_g(row["recipe_amount"]),
                grind_duration_s=_ms_to_s(row["grind_duration"]),
                disc_distance_um=round(row["grind_ddd"] / 10, 1) if row["grind_ddd"] else None,
            )
        )
    data.brews_total = conn.execute("SELECT COUNT(*) FROM brew_events").fetchone()[0]

    # Whole history of successful grinds with their (latest) shot
    for row in conn.execute(
        """
        SELECT g.grind_id, g.grind_date_time, g.grind_weight, g.grind_ddd,
               d.recipe_type_id, d.recipe_brew_weight,
               (SELECT b.brew_validity FROM brew_events b WHERE b.grind_id = g.grind_id
                ORDER BY b.brew_id DESC LIMIT 1) AS brew_validity,
               (SELECT b.brew_mass FROM brew_events b WHERE b.grind_id = g.grind_id
                ORDER BY b.brew_id DESC LIMIT 1) AS brew_mass,
               (SELECT b.brew_duration FROM brew_events b WHERE b.grind_id = g.grind_id
                ORDER BY b.brew_id DESC LIMIT 1) AS brew_duration
        FROM grind_log g LEFT JOIN recipe_data d ON d.recipe_data_id = g.recipe_data_id
        WHERE g.grind_successfull
        ORDER BY g.grind_id
        """
    ):
        grind_time = _parse_time(row["grind_date_time"])
        if grind_time is None:
            continue
        key = grind_segment.get(row["grind_id"])
        segment = data.segments.get(key) if key else None
        data.history.append(
            HistoryPoint(
                time=grind_time,
                segment_key=key,
                # same source as the type counters
                recipe_type=(segment.recipe_type if segment else None)
                or recipe_types.get(row["recipe_type_id"]),
                dose_g=_mg_to_g(row["grind_weight"]) or None,
                disc_distance_um=round(row["grind_ddd"] / 10, 1) if row["grind_ddd"] else None,
                yield_g=_mg_to_g(row["brew_mass"]) or None,
                shot_time_s=_ms_to_s(row["brew_duration"]) or None,
                target_yield_g=_mg_to_g(row["recipe_brew_weight"]) or None,
                shot_valid=row["brew_validity"] != 0,
            )
        )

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
        # The setting counts from 0, recipe slots (recipe_index) from 1:
        # confirmed on the grinder, slot 1 selected -> "0", slot 2 -> "1".
        data.selected_recipe_index = int(value) + 1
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


def suggest_name(data: GrinderData, segment: RecipeSegment) -> str | None:
    """Best existing name for a (new) segment.

    Prefers the newest named segment with the same type, mode and icon (a recipe
    that moved to another slot), then one with the same type, then the name the
    same slot had before.
    """
    named = [s for k, s in data.segments.items() if k in data.segment_names and k != segment.key]
    for match in (
        lambda s: (
            (s.recipe_type, s.mode, s.icon) == (segment.recipe_type, segment.mode, segment.icon)
        ),
        lambda s: s.recipe_type == segment.recipe_type,
        lambda s: s.slot == segment.slot,
    ):
        candidates = [s for s in named if match(s)]
        if candidates:
            return data.segment_names[candidates[-1].key]
    return None
