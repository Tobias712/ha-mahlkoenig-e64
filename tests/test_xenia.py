"""Tests for the emulated Xenia machine and the scale shot detector."""

from __future__ import annotations

from e64local.shot_detector import MAX_SHOT_S, ShotDetector
from e64local.xenia import (
    FINISHING_HOLD_S,
    PATH_BREWRATIO,
    PATH_MACHINE,
    PATH_MAKO,
    PATH_SCRIPTS_EXECUTE,
    SHOT_WINDOW_S,
    XeniaMachine,
)


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_idle_machine_is_ready() -> None:
    clock = Clock()
    m = XeniaMachine(clock=clock)
    assert not m.connected
    mako = m.handle("GET", PATH_MAKO, None)
    assert mako["MA_STATUS"] == 1
    assert mako["MA_EXTRACTION_STATUS"] == 0
    assert mako["TANK_LEVEL"] == 1
    assert m.connected
    assert m.handle("GET", PATH_MACHINE + "/", None)["MA_SN"] == "0000000000"


def test_full_shot_cycle() -> None:
    clock = Clock()
    m = XeniaMachine(clock=clock)
    m.handle("POST", PATH_BREWRATIO, {"SYNC_BEVERAGE_WEIGHT": "36.0", "SYNC_FILTER": "x"})
    assert m.target_weight_g == 36.0
    m.handle("POST", PATH_SCRIPTS_EXECUTE, {"ID": 9})
    assert m.phase == "running"
    clock.t += 12.5
    mako = m.handle("GET", PATH_MAKO, None)
    assert mako["MA_STATUS"] == 3
    assert mako["REAL_EXTRACTION_TIME_MS"] == 12500

    shot = m.report_shot(27.3, 38.24)
    assert shot.accepted_by_grinder
    assert shot.target_weight_g == 36.0
    mako = m.handle("GET", PATH_MAKO, None)
    assert mako["MA_STATUS"] == 4
    assert mako["MA_EXTRACTION_STATUS"] == 1
    assert mako["REAL_EXTRACTION_TIME_MS"] == 27300
    assert mako["PU_SENS_FLOW_METER_VOLUME"] == 38.2

    clock.t += FINISHING_HOLD_S
    assert m.phase == "idle"
    assert m.handle("GET", PATH_MAKO, None)["MA_STATUS"] == 1


def test_short_and_aborted_shots_are_not_accepted() -> None:
    clock = Clock()
    m = XeniaMachine(clock=clock)
    assert not m.report_shot(9.0, 20.0).accepted_by_grinder
    m.start_shot()
    shot = m.abort_shot()
    assert shot.aborted
    assert m.handle("GET", PATH_MAKO, None)["MA_EXTRACTION_STATUS"] == 2


def test_unreported_shot_times_out_as_aborted() -> None:
    clock = Clock()
    m = XeniaMachine(clock=clock)
    m.start_shot()
    clock.t += SHOT_WINDOW_S
    assert m.phase == "finishing"
    assert m.last_shot is not None
    assert m.last_shot.aborted


def test_unknown_paths_answer_empty() -> None:
    m = XeniaMachine(clock=Clock())
    assert m.handle("GET", "/", None) == {}
    assert m.handle("POST", PATH_BREWRATIO, None) == {}


def _pour(d: ShotDetector, start: float, grams_per_s: float, seconds: int, base: float = 0.0):
    result = None
    for i in range(1, seconds + 1):
        result = d.update_weight(start + i, base + grams_per_s * i) or result
    return result


def test_shot_ends_when_weight_is_stable() -> None:
    d = ShotDetector()
    d.start(0.0, 0.0)
    assert _pour(d, 0.0, 1.5, 26) is None  # 39 g after 26 s
    assert d.check(29.0) is None
    shot = d.check(30.0)
    assert shot is not None
    assert shot.ended_by == "stable"
    assert shot.duration_s == 26.0  # waiting time not counted
    assert shot.weight_g == 39.0
    assert not d.active


def test_noise_does_not_extend_shot() -> None:
    d = ShotDetector()
    d.start(0.0, 120.0)  # cup on the scale, not tared
    _pour(d, 0.0, 1.5, 24, base=120.0)
    d.update_weight(25.0, 156.1)  # +0.1 g jitter
    shot = d.check(28.0)
    assert shot is not None
    assert shot.duration_s == 24.0
    assert shot.weight_g == 36.1


def test_shot_ends_with_scale_timer() -> None:
    d = ShotDetector()
    d.start(0.0, 0.0)
    d.update_timer(1.0, True)
    _pour(d, 0.0, 1.5, 20)
    shot = d.update_timer(28.0, False)
    assert shot is not None
    assert shot.ended_by == "timer"
    assert shot.duration_s == 27.0  # measured from the timer start


def test_timer_stop_without_yield_is_ignored() -> None:
    d = ShotDetector()
    d.start(0.0, 0.0)
    d.update_timer(1.0, True)
    assert d.update_timer(2.0, False) is None
    assert d.active


def test_no_yield_times_out() -> None:
    d = ShotDetector()
    d.start(0.0, 0.0)
    assert d.check(MAX_SHOT_S - 1) is None
    shot = d.check(MAX_SHOT_S)
    assert shot is not None
    assert shot.ended_by == "timeout"


def test_updates_without_start_do_nothing() -> None:
    d = ShotDetector()
    assert d.update_weight(1.0, 30.0) is None
    assert d.update_timer(1.0, False) is None
    assert d.check(500.0) is None


def test_shot_started_by_scale_timer_ends_with_timer() -> None:
    d = ShotDetector()
    d.start(0.0, 1.2, timer_running=True)  # timer started with the first drops
    _pour(d, 0.0, 1.1, 20, base=1.2)
    shot = d.update_timer(21.4, False)
    assert shot is not None
    assert shot.ended_by == "timer"
    assert shot.duration_s == 21.4
    assert shot.weight_g == 22.0


def test_auto_tare_after_start_becomes_new_zero() -> None:
    d = ShotDetector()
    d.start(0.0, 161.8)  # cup not yet tared at the start
    d.update_weight(0.5, 0.0)  # scale tares itself
    _pour(d, 0.5, 1.5, 20)
    shot = d.check(25.0)
    assert shot is not None
    assert shot.weight_g == 30.0


def test_cup_lifted_after_yield_ends_shot_with_peak() -> None:
    d = ShotDetector()
    d.start(0.0, 0.0)
    _pour(d, 0.0, 1.5, 20)  # 30 g, last rise at 20 s
    shot = d.update_weight(21.0, -150.0)  # cup lifted, not a tare
    assert shot is not None
    assert shot.ended_by == "removed"
    assert shot.weight_g == 30.0
    assert shot.duration_s == 20.0
    assert not d.active


def test_timer_after_knob_restarts_measurement() -> None:
    d = ShotDetector()
    d.start(0.0, 42.4)  # knob pressed, cup on the scale
    d.update_weight(10.0, 52.3)  # cup moved, not coffee
    d.update_weight(36.0, 0.0)  # scale tares itself
    d.update_timer(37.0, True)  # first drops
    _pour(d, 37.0, 1.2, 20)
    shot = d.update_timer(58.0, False)
    assert shot is not None
    assert shot.ended_by == "timer"
    assert shot.duration_s == 21.0
    assert shot.weight_g == 24.0


def test_machine_switched_off_reports_off() -> None:
    clock = Clock()
    m = XeniaMachine(clock=clock)
    m.powered = False
    assert m.handle("GET", PATH_MAKO, None)["MA_STATUS"] == 0
    m.powered = True
    assert m.handle("GET", PATH_MAKO, None)["MA_STATUS"] == 1


def test_running_shot_ignores_powered_flag() -> None:
    clock = Clock()
    m = XeniaMachine(clock=clock)
    m.powered = False
    m.handle("POST", PATH_SCRIPTS_EXECUTE, {"ID": 9})
    assert m.handle("GET", PATH_MAKO, None)["MA_STATUS"] == 3
