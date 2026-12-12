"""Tests for the long-term statistics built from the whole grinder history."""

from __future__ import annotations

from datetime import UTC, datetime

from e64local.history_stats import build_series, signature, slug
from e64local.parser import parse_database, type_label
from fixture_db import build_db


def _data():
    return parse_database(build_db(), datetime(2026, 12, 12, tzinfo=UTC))


def test_history_contains_successful_grinds_with_their_shot():
    data = _data()
    # g1 has no timestamp, g3 failed
    assert [p.time.isoformat() for p in data.history] == [
        "2026-12-11T06:00:00+00:00",
        "2026-12-12T07:30:00+00:00",
    ]
    first = data.history[0]
    assert (first.dose_g, first.yield_g, first.shot_time_s, first.ratio) == (18.1, 36.2, 25.0, 2.0)
    assert first.disc_distance_um == 105.0
    assert first.recipe_type == "DoubleShot"


def test_counter_series_are_cumulative_per_hour():
    series = {s.object_id: s for s in build_series(_data(), "A1B2C3")}
    grinds = series["a1b2c3_grinds"]
    assert grinds.has_sum
    assert [(r["start"].isoformat(), r["sum"]) for r in grinds.rows] == [
        ("2026-12-11T06:00:00+00:00", 1),
        ("2026-12-12T07:00:00+00:00", 2),
    ]
    assert series["a1b2c3_type_double"].name == "Mahlungen Double"
    assert series["a1b2c3_type_single"].rows[-1]["sum"] == 1
    assert series["a1b2c3_shots"].rows[-1]["sum"] == 2


def test_measurement_series_have_mean_min_max_and_units():
    series = {s.object_id: s for s in build_series(_data(), "A1B2C3")}
    out = series["a1b2c3_out"]
    assert (out.unit, out.unit_class, out.has_sum) == ("g", "mass", False)
    assert out.rows[0] == {
        "start": datetime(2026, 12, 11, 6, tzinfo=UTC),
        "mean": 36.2,
        "min": 36.2,
        "max": 36.2,
    }
    assert series["a1b2c3_shot_time"].unit_class == "duration"
    assert series["a1b2c3_ratio"].rows[0]["mean"] == 2.0


def test_named_recipes_get_a_series_and_change_the_signature():
    data = _data()
    before = signature(data)
    assert not any("_recipe_" in s.object_id for s in build_series(data, "A1B2C3"))
    data.segment_names = {"2:2": "Doppio Hausmischung"}
    series = {s.object_id: s for s in build_series(data, "A1B2C3")}
    recipe = series["a1b2c3_recipe_doppio_hausmischung"]
    assert recipe.name == "Mahlungen Doppio Hausmischung"
    assert recipe.rows[-1]["sum"] == 1
    assert signature(data) != before


def test_slug_and_type_label():
    assert slug("Espresso für Gäste!") == "espresso_fuer_gaeste"
    assert slug("***") == "unbenannt"
    assert type_label("DoubleShot") == "Double"
    assert type_label("Shot") == "Shot"
    assert type_label(None) == "?"


def _point(yield_g, shot_time_s, target=44.0, valid=True):
    from e64local.parser import HistoryPoint

    return HistoryPoint(
        time=datetime(2026, 12, 1, 8, tzinfo=UTC),
        segment_key=None,
        recipe_type="DoubleShot",
        dose_g=18.0,
        disc_distance_um=110.0,
        yield_g=yield_g,
        shot_time_s=shot_time_s,
        target_yield_g=target,
        shot_valid=valid,
    )


def test_shot_filter_drops_implausible_shots():
    from e64local.history_stats import ShotFilter

    flt = ShotFilter()  # 15 g, 10 s, 200 %
    assert flt.accepts(_point(44.1, 20.5))
    assert not flt.accepts(_point(1.4, 5.0))  # aborted
    assert not flt.accepts(_point(43.7, 8.0))  # too short
    assert not flt.accepts(_point(94.2, 24.0))  # scale left running
    assert not flt.accepts(_point(None, None))  # no shot at all
    assert not flt.accepts(_point(40.0, 25.0, valid=False))
    assert ShotFilter(max_out_percent=0).accepts(_point(94.2, 24.0))  # no upper limit


def test_filter_changes_series_and_signature():
    from e64local.history_stats import ShotFilter

    data = _data()
    strict = ShotFilter(min_out_g=30)  # drops the 20 g shot of the fixture
    series = {s.object_id: s for s in build_series(data, "A1B2C3", strict)}
    assert series["a1b2c3_shots"].rows[-1]["sum"] == 1
    assert series["a1b2c3_grinds"].rows[-1]["sum"] == 2  # grinds always count
    assert signature(data, strict) != signature(data, ShotFilter())
