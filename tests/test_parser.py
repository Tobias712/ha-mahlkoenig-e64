"""Tests for the database parser."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta, timezone

import pytest

from e64local.parser import DatabaseError, SchemaError, parse_database
from fixture_db import build_db

BERLIN = timezone(timedelta(hours=1))


def test_parses_last_grind_and_shot() -> None:
    data = parse_database(build_db(), datetime(2026, 12, 12, tzinfo=BERLIN))
    grind = data.last_grind
    assert grind is not None
    assert grind.grind_id == 4
    assert grind.weight_g == 9.05
    assert grind.duration_s == 5.0
    assert grind.disc_distance_um == 109.0
    assert grind.trigger == "StartButton"
    assert grind.recipe_type == "SingleShot"
    assert grind.time == datetime(2026, 12, 12, 7, 30, tzinfo=UTC)

    brew = data.last_brew
    assert brew is not None
    assert (brew.brew_id, brew.grind_id) == (2, 4)
    assert brew.yield_g == 20.0
    assert brew.duration_s == 24.5
    assert brew.dose_g == 9.05
    assert brew.ratio == 2.21
    assert brew.grind_time == grind.time


def test_recent_lists_are_oldest_first() -> None:
    data = parse_database(build_db())
    assert [g.grind_id for g in data.recent_grinds] == [1, 2, 3, 4]
    assert [b.brew_id for b in data.recent_brews] == [1, 2]
    assert data.recent_grinds[0].time is None  # empty timestamp handled


def test_counters() -> None:
    data = parse_database(build_db(), datetime(2026, 12, 12, tzinfo=BERLIN))
    assert data.grinds_total == 4
    assert data.grinds_successful == 3
    assert data.brews_total == 2
    assert data.total_ground_kg == 0.045
    # Today (Berlin) only grind 4 succeeded; grind 3 failed.
    assert data.grinds_since == 1
    assert data.brews_since == 1


def test_recipes_settings_and_alerts() -> None:
    data = parse_database(build_db())
    assert data.schema_version == 31
    assert data.selected_recipe_index == 2
    recipe = data.selected_recipe
    assert recipe is not None
    assert (recipe.mode, recipe.dose_g, recipe.coarseness) == ("ByWeight", 18.0, 130)
    assert (recipe.brew_time_s, recipe.brew_weight_g) == (24.0, 38.0)
    assert data.standby_after_s == 1800
    assert data.predicted_grind_size_um == 108.8
    assert [a.name for a in data.active_alerts] == ["AgsaBlockage"]


def test_secrets_never_leave_the_parser() -> None:
    dump = repr(asdict(parse_database(build_db())))
    assert "SHOULD-NOT-LEAK" not in dump


def test_non_wal_database_also_works() -> None:
    assert parse_database(build_db(wal=False)).last_grind is not None


def test_unknown_version_is_reported_not_rejected() -> None:
    assert parse_database(build_db(version="99")).schema_version == 99


@pytest.mark.parametrize("raw", [b"", b"<html>no</html>", b"SQLite format 3\x00" + b"\x00" * 50])
def test_rejects_garbage(raw: bytes) -> None:
    with pytest.raises(DatabaseError):
        parse_database(raw)


def test_rejects_truncated_copy() -> None:
    raw = build_db()
    with pytest.raises(DatabaseError):
        parse_database(raw[: len(raw) // 2])


def test_missing_column_raises_schema_error() -> None:
    with pytest.raises(SchemaError, match=r"brew_events\.brew_mass"):
        parse_database(build_db(drop_column=True))


def test_grind_uses_historic_recipe_version() -> None:
    data = parse_database(build_db())
    g2 = next(g for g in data.recent_grinds if g.grind_id == 2)
    assert g2.target is not None
    # Grind 2 used the older version of slot 2 (17 g), not today's 18 g.
    assert (g2.target.dose_g, g2.target.coarseness, g2.target.brew_weight_g) == (17.0, 125, 36.0)
    assert g2.dose_deviation_g == 1.1
    last = data.last_grind
    assert last is not None and last.target is not None
    assert last.target.mode == "ByWeight"
    assert last.dose_deviation_g == 0.05


def test_failed_grind_has_no_deviation() -> None:
    data = parse_database(build_db())
    g3 = next(g for g in data.recent_grinds if g.grind_id == 3)
    assert g3.dose_deviation_g is None


def test_shot_targets_and_deviations() -> None:
    data = parse_database(build_db())
    b1, b2 = data.recent_brews
    assert (b1.recipe_index, b1.target_yield_g, b1.target_time_s) == (2, 36.0, 24.0)
    assert (b1.yield_deviation_g, b1.time_deviation_s) == (0.2, 1.0)
    assert (b2.recipe_index, b2.target_yield_g, b2.target_time_s) == (1, 20.0, 25.0)
    assert (b2.yield_deviation_g, b2.time_deviation_s) == (0.0, -0.5)


def test_recipe_usage() -> None:
    data = parse_database(build_db(), datetime(2026, 12, 12, tzinfo=BERLIN))
    assert data.recipe_usage[2].total == 2  # grinds 1 and 2 (grind 3 failed)
    assert data.recipe_usage[2].today == 0
    assert data.recipe_usage[1].total == 1
    assert data.recipe_usage[1].today == 1


def test_recipe_labels() -> None:
    data = parse_database(build_db())
    assert data.recipe_label(2) == "Rezept 2 · DoubleShot"
    assert data.recipe_label(9) == "Rezept 9"
    assert data.recipe_label(None) is None
    data.recipe_names = {2: "Hausmischung"}
    assert data.recipe_label(2) == "Hausmischung"


def test_usage_without_slot_counts_unassigned_grinds() -> None:
    data = parse_database(build_db())
    assigned = sum(u.total for u in data.recipe_usage.values())
    assert assigned + data.usage_without_slot.total == data.grinds_successful
