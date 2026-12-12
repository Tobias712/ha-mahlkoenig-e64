"""Tests for the sustained-load detector (shot detection on the espresso machine)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from e64local.detector import Action, SustainedLoadDetector

T0 = datetime(2026, 12, 12, 8, 30, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def test_grinder_mode_fires_on_rising_edge_only():
    det = SustainedLoadDetector(threshold_w=50)
    assert det.update(3, at(0)) is Action.NONE
    assert det.update(400, at(10)) is Action.TRIGGER
    assert det.update(420, at(12)) is Action.NONE  # same grind
    assert det.update(2, at(20)) is Action.NONE
    assert det.update(380, at(60)) is Action.TRIGGER  # next grind


def test_keep_warm_pulse_is_ignored():
    """Real pattern: ~10 s pulse of up to 1,100 W, then back to ~2 W."""
    det = SustainedLoadDetector(threshold_w=100, min_duration_s=45)
    assert det.update(1100, at(0)) is Action.SCHEDULE_CHECK
    assert det.update(2, at(10)) is Action.CANCEL_CHECK
    assert det.check(at(45)) is False


def test_reheating_after_shot_fires_once():
    """Real pattern: 1-4 min of 160-1,300 W without dropping back."""
    det = SustainedLoadDetector(threshold_w=100, min_duration_s=45)
    assert det.update(1300, at(0)) is Action.SCHEDULE_CHECK
    for t, w in ((10, 900), (20, 160), (30, 700)):
        assert det.update(w, at(t)) is Action.NONE
    assert det.update(800, at(50)) is Action.TRIGGER
    assert det.update(600, at(60)) is Action.NONE
    assert det.check(at(70)) is False  # already fired
    assert det.update(2, at(120)) is Action.NONE


def test_check_fires_when_no_new_reading_arrives():
    det = SustainedLoadDetector(threshold_w=100, min_duration_s=45)
    det.update(500, at(0))
    assert det.check(at(30)) is False
    assert det.check(at(45)) is True
    assert det.check(at(46)) is False


def test_unavailable_resets():
    det = SustainedLoadDetector(threshold_w=100, min_duration_s=45)
    det.update(500, at(0))
    assert det.update(None, at(10)) is Action.CANCEL_CHECK
    assert det.check(at(60)) is False
