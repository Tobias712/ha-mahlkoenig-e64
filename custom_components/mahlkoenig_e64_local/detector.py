"""Detect a sustained load in a power reading (no Home Assistant dependency).

Used for two triggers:

* a plug on the grinder: any rise above the threshold is a grind
  (minimum duration 0);
* a plug on the espresso machine: the machine keeps its boiler warm with short
  heating pulses that drop back to standby after one or two readings. After a
  shot (or steaming), it reheats for a minute or more without dropping back.
  So "above the threshold for at least N seconds without interruption" marks a
  shot, while normal keep-warm pulses are ignored.

Example from a tested setup (espresso machine with boiler, Zigbee plug that
reports about every 10 s): keep-warm pulses of 300-1,300 W for 10-30 s,
then about 2 W; after a shot 45 s (machine hot for hours, single shot) up to
4 minutes (morning, double shot) of 160-1,300 W without dropping back.
Hence the suggestion 100 W / 40 s.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class Action(Enum):
    """What the caller should do after a new reading."""

    NONE = "none"
    TRIGGER = "trigger"  # start the downloads now
    SCHEDULE_CHECK = "schedule_check"  # call check() after min_duration seconds
    CANCEL_CHECK = "cancel_check"  # the load ended before min_duration


@dataclass
class SustainedLoadDetector:
    """Fires once per period in which the power stays at or above the threshold."""

    threshold_w: float
    min_duration_s: float = 0.0
    _above_since: datetime | None = None
    _fired: bool = False

    def update(self, watts: float | None, now: datetime) -> Action:
        """Feed a new reading (None for unknown/unavailable)."""
        above = watts is not None and watts >= self.threshold_w
        if not above:
            was_waiting = self._above_since is not None and not self._fired
            self._above_since = None
            self._fired = False
            return Action.CANCEL_CHECK if was_waiting else Action.NONE
        if self._above_since is None:
            self._above_since = now
            self._fired = False
            if self.min_duration_s <= 0:
                self._fired = True
                return Action.TRIGGER
            return Action.SCHEDULE_CHECK
        return Action.TRIGGER if self._due(now) else Action.NONE

    def check(self, now: datetime) -> bool:
        """Call after min_duration; True if the load is still on (fires once)."""
        return self._due(now)

    def _due(self, now: datetime) -> bool:
        if self._above_since is None or self._fired:
            return False
        if (now - self._above_since).total_seconds() >= self.min_duration_s:
            self._fired = True
            return True
        return False
