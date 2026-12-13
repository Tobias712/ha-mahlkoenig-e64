"""Detect the end of a shot from a scale in Home Assistant (e.g. an Acaia).

The shot starts when the grinder's rotary knob is pressed (Grind-by-Sync asks
to start the pump right then) or, without a knob press, when the scale's timer
starts. It ends when

* the scale's timer stops (if a timer entity is used and it ran), or
* the weight has stopped rising for ``STABLE_S`` seconds after at least
  ``MIN_YIELD_G`` reached the cup. The end time is then the last rise, so the
  waiting time does not count as extraction time, or
* the cup is lifted off the scale after at least ``MIN_YIELD_G`` reached it.
  The shot then ends at the last rise with the highest weight.

If the knob was pressed first and the scale's timer starts later, the shot is
measured from the timer start, with the weight at that moment as zero.

Weight is measured relative to the weight at the start (cup tared or not). If
the scale tares itself right after the start (Acaia auto-tare when the timer
starts, or after the cup was put on), the lower weight becomes the new zero.
No Home Assistant imports, so the logic can be tested on its own.
"""

from __future__ import annotations

from dataclasses import dataclass

# A rise smaller than this counts as noise (scales jitter by 0.1 g).
RISE_G = 0.3
# Weight unchanged for this long → shot over.
STABLE_S = 4.0
# Less than this in the cup is no shot (flush, nudged scale).
MIN_YIELD_G = 5.0
# A drop to within this of 0 g is the scale taring itself, not a lifted cup.
TARE_G = 1.0
# Give up after this long without an end.
MAX_SHOT_S = 120.0


@dataclass(frozen=True, slots=True)
class DetectedShot:
    """A finished shot."""

    duration_s: float
    weight_g: float
    ended_by: str  # "timer", "stable", "removed" or "timeout"


class ShotDetector:
    """Feed weight and timer updates; returns a DetectedShot once."""

    def __init__(self) -> None:
        self._start: float | None = None
        self._baseline = 0.0
        self._weight: float | None = None
        self._peak = 0.0
        self._last_rise = 0.0
        self._timer_seen = False

    @property
    def active(self) -> bool:
        """A shot is being measured."""
        return self._start is not None

    def start(self, now: float, weight: float | None, *, timer_running: bool = False) -> None:
        """Knob pressed or scale timer started: begin measuring."""
        self._start = now
        self._baseline = weight if weight is not None else 0.0
        self._weight = weight
        self._peak = self._baseline
        self._last_rise = now
        self._timer_seen = timer_running

    def cancel(self) -> None:
        """Stop measuring without a result."""
        self._start = None

    def update_weight(self, now: float, weight: float | None) -> DetectedShot | None:
        """New weight reading (None = scale unavailable)."""
        if self._start is None or weight is None:
            return self.check(now)
        self._weight = weight
        if weight <= self._baseline - RISE_G and (
            self._peak == self._baseline or abs(weight) <= TARE_G
        ):
            # Scale tared (before the coffee, or after the cup was put on and
            # the Acaia zeroed it): new zero.
            self._baseline = self._peak = weight
            self._last_rise = now
            return self.check(now)
        if weight <= self._baseline - RISE_G and self._peak - self._baseline >= MIN_YIELD_G:
            # Cup lifted off the scale: the shot ended with the highest weight.
            self._weight = self._peak
            return self._end(self._last_rise, "removed")
        if weight >= self._peak + RISE_G:
            self._peak = weight
            self._last_rise = now
        return self.check(now)

    def update_timer(self, now: float, running: bool | None) -> DetectedShot | None:
        """Scale timer changed."""
        if self._start is None:
            return None
        if running:
            if not self._timer_seen:
                # Knob pressed earlier, the timer marks the actual start (Acaia
                # starts it with the first drops): measure from here.
                self._start = self._last_rise = now
                if self._weight is not None:
                    self._baseline = self._peak = self._weight
            self._timer_seen = True
            return None
        if running is False and self._timer_seen and self._yield() >= MIN_YIELD_G:
            return self._end(now, "timer")
        return None

    def check(self, now: float) -> DetectedShot | None:
        """Time passed (call periodically): stable weight or timeout."""
        if self._start is None:
            return None
        if self._yield() >= MIN_YIELD_G and now - self._last_rise >= STABLE_S:
            return self._end(self._last_rise, "stable")
        if now - self._start >= MAX_SHOT_S:
            return self._end(now, "timeout")
        return None

    def _yield(self) -> float:
        return max(0.0, (self._weight if self._weight is not None else 0.0) - self._baseline)

    def _end(self, end: float, reason: str) -> DetectedShot:
        assert self._start is not None
        shot = DetectedShot(
            duration_s=round(max(0.0, end - self._start), 1),
            weight_g=round(self._yield(), 1),
            ended_by=reason,
        )
        self._start = None
        return shot
