"""Tests for the database parser."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from e64local.parser import DatabaseError, SchemaError, parse_database, suggest_name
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


def test_segments_follow_slot_history() -> None:
    data = parse_database(build_db(), datetime(2026, 12, 12, tzinfo=BERLIN))
    assert list(data.segments) == ["2:2", "1:1"]
    # A dose change (recipe version 3, 17 g) does not start a new segment.
    g1, g2 = data.recent_grinds[0], data.recent_grinds[1]
    assert g1.segment_key == g2.segment_key == "2:2"
    assert data.segments["2:2"].usage.total == 2  # grind 3 failed
    assert data.segments["1:1"].usage.today == 1
    assert {t: u.total for t, u in data.type_usage.items()} == {"DoubleShot": 2, "SingleShot": 1}
    assert sum(s.usage.total for s in data.segments.values()) == data.grinds_successful


def test_type_change_starts_new_segment() -> None:
    data = parse_database(build_db(reconfigure_slot1=True, grind_after_reconfigure=True))
    assert list(data.segments) == ["2:2", "1:1", "1:4"]
    assert not data.is_current("1:1") and data.is_current("1:4")
    assert data.segment_label("1:1") == "Platz 1 · Single (bis 12.12.2026)"
    assert data.segment_label("1:4") == "Platz 1 · Double"
    assert data.recipe_label(1) == "Platz 1 · Double"
    assert data.last_grind is not None and data.last_grind.segment_key == "1:4"


def test_reconfigured_slot_without_grind_gets_segment() -> None:
    data = parse_database(build_db(reconfigure_slot1=True))
    assert "1:4" in data.segments and data.is_current("1:4")
    assert data.segments["1:4"].usage.total == 0


def test_same_name_joins_segments_across_slots() -> None:
    data = parse_database(build_db(reconfigure_slot1=True, grind_after_reconfigure=True))
    data.segment_names = {"2:2": "Hausmischung", "1:4": "Hausmischung"}
    groups = data.recipe_groups()
    assert sorted(s.key for s in groups["Hausmischung"]) == ["1:4", "2:2"]
    assert sum(s.usage.total for s in groups["Hausmischung"]) == 3
    assert "1:1" in groups  # unnamed segment stays its own group
    assert data.segment_label("1:4") == "Hausmischung"


def test_suggest_name() -> None:
    data = parse_database(build_db(reconfigure_slot1=True))
    data.segment_names = {"2:2": "Hausmischung", "1:1": "Kleiner Espresso"}
    # New double shot on slot 1: same type/mode/icon as the named slot-2 recipe.
    assert suggest_name(data, data.segments["1:4"]) == "Hausmischung"
    data.segment_names = {"1:1": "Kleiner Espresso"}
    # No double shot named yet: fall back to the slot's previous name.
    assert suggest_name(data, data.segments["1:4"]) == "Kleiner Espresso"
    data.segment_names = {}
    assert suggest_name(data, data.segments["1:4"]) is None


def test_last_shot_carries_its_own_grind_data() -> None:
    data = parse_database(build_db(), datetime(2026, 12, 12, tzinfo=UTC))
    brew = data.last_brew
    assert (brew.dose_g, brew.target_dose_g, brew.dose_deviation_g) == (9.05, 9.0, 0.05)
    assert (brew.grind_duration_s, brew.disc_distance_um) == (5.0, 109.0)


def test_shot_pending() -> None:
    data = parse_database(build_db())
    # Fixture: the newest grind (4) has its shot.
    assert data.shot_pending is False
    newer = replace(
        data.recent_grinds[-1], grind_id=5, time=data.recent_grinds[-1].time + timedelta(minutes=3)
    )
    data.recent_grinds.append(newer)
    assert data.shot_pending is newer.gbs_enabled
    newer = replace(newer, gbs_enabled=True)
    data.recent_grinds[-1] = newer
    assert data.shot_pending is True
    # Without Grind-by-Sync the scale sends no shot data.
    data.recent_grinds[-1] = replace(newer, gbs_enabled=False)
    assert data.shot_pending is False
    data.recent_grinds[-1] = newer
    # A failed grind never waits for a shot.
    data.recent_grinds[-1] = replace(newer, successful=False)
    assert data.shot_pending is False
    data.recent_brews.clear()
    assert data.shot_pending is data.recent_grinds[-2].gbs_enabled
