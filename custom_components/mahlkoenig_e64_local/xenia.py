"""Emulated espresso machine for the grinder's Grind-by-Sync (Xenia protocol).

With *Connectivity → Machine To Machine → Enable Xenia* the E64 WS polls an
espresso machine on the local network every 2 s over plain HTTP (port 80):

* ``GET  /api/v2/machine``          identity of the machine
* ``GET  /api/v2/mako``             machine status and the running/finished shot
* ``POST /api/v2/brewratio``        sent by the grinder after a GbS grind (target weight)
* ``POST /api/v2/scripts/execute``  sent when the rotary knob is pressed (shot starts)

After a shot the machine reports ``MA_STATUS`` 4 (active finishing) with the
extraction time and the beverage weight; the grinder then runs its own
Grind-by-Sync algorithm and adjusts the burrs for the next shot. Shots of
10 s or less, over 80 s or flagged as aborted are ignored by the grinder.

This module is the state machine only (no HTTP, no Home Assistant), so it can
be tested on its own. Protocol details (paths, JSON keys, status codes) follow
github.com/ressl/mahlkoenig-e64-ws (MIT License, Copyright (c) 2026 Robert
Ressl, see THIRD_PARTY_NOTICES.md) and github.com/Skamba/gbs-anywhere.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum
import time
from typing import Any

PATH_MACHINE = "/api/v2/machine"
PATH_MAKO = "/api/v2/mako"
PATH_BREWRATIO = "/api/v2/brewratio"
PATH_SCRIPTS_EXECUTE = "/api/v2/scripts/execute"

DEFAULT_PORT = 80
MAX_BODY_BYTES = 4096

# The grinder ignores shots outside this window.
MIN_SHOT_MS = 10_000
MAX_SHOT_MS = 80_000

# The grinder counts as connected while it polled within this time.
CONNECTED_TIMEOUT_S = 10.0
# How long the finished shot stays visible to the grinder.
FINISHING_HOLD_S = 6.0
# A shot that is never reported ends as aborted after this time.
SHOT_WINDOW_S = 180.0

EXTRACTION_IDLE = 0
EXTRACTION_RUNNING_OR_FINISHED = 1
EXTRACTION_ABORTED = 2


class MachineStatus(IntEnum):
    """MA_STATUS codes."""

    OFF = 0
    ON = 1
    ECO = 2
    ACTIVE_SERVING = 3
    ACTIVE_FINISHING = 4


@dataclass(frozen=True, slots=True)
class ReportedShot:
    """A shot handed to the grinder."""

    reported_at: datetime
    duration_s: float
    weight_g: float
    aborted: bool
    target_weight_g: float | None

    @property
    def accepted_by_grinder(self) -> bool:
        """Whether the grinder will use it (time window, not aborted)."""
        return not self.aborted and MIN_SHOT_MS < self.duration_s * 1000 <= MAX_SHOT_MS


def _float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


class XeniaMachine:
    """State of the emulated machine: idle → running → finishing → idle."""

    def __init__(
        self,
        *,
        serial: str = "0000000000",
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.serial = serial
        self._clock = clock
        self._phase = "idle"
        self._phase_start = 0.0
        self._final_ms = 0
        self._final_weight = 0.0
        self._final_aborted = False
        self.target_weight_g: float | None = None
        self.last_poll: float | None = None
        self.last_shot: ReportedShot | None = None
        # False while the real espresso machine is switched off: the grinder then
        # sees the Xenia as off (MA_STATUS 0) and can go to standby.
        self.powered = True

    # -- state -------------------------------------------------------------

    def _advance(self) -> None:
        now = self._clock()
        if self._phase == "running" and now - self._phase_start >= SHOT_WINDOW_S:
            self._finish(duration_s=now - self._phase_start, weight_g=0.0, aborted=True)
        elif self._phase == "finishing" and now - self._phase_start >= FINISHING_HOLD_S:
            self._phase = "idle"

    @property
    def phase(self) -> str:
        """idle, running (knob pressed, shot not yet reported) or finishing."""
        self._advance()
        return self._phase

    @property
    def connected(self) -> bool:
        """The grinder polled recently."""
        return self.last_poll is not None and (
            self._clock() - self.last_poll <= CONNECTED_TIMEOUT_S
        )

    @property
    def running_since(self) -> float | None:
        """Clock value when the knob was pressed, while a shot is running."""
        return self._phase_start if self.phase == "running" else None

    def _finish(self, *, duration_s: float, weight_g: float, aborted: bool) -> ReportedShot:
        self._phase = "finishing"
        self._phase_start = self._clock()
        self._final_ms = max(0, min(600_000, round(duration_s * 1000)))
        self._final_weight = max(0.0, round(weight_g, 1))
        self._final_aborted = aborted
        self.last_shot = ReportedShot(
            reported_at=datetime.now(UTC),
            duration_s=round(self._final_ms / 1000, 1),
            weight_g=self._final_weight,
            aborted=aborted,
            target_weight_g=self.target_weight_g,
        )
        return self.last_shot

    # -- events from the grinder --------------------------------------------

    def start_shot(self) -> None:
        """Rotary knob pressed (or shot started by hand)."""
        self._phase = "running"
        self._phase_start = self._clock()

    def report_shot(self, duration_s: float, weight_g: float) -> ReportedShot:
        """Hand a finished shot to the grinder."""
        self._advance()
        return self._finish(duration_s=duration_s, weight_g=weight_g, aborted=False)

    def abort_shot(self) -> ReportedShot:
        """End the running shot without adjusting the grinder."""
        elapsed = self._clock() - self._phase_start if self._phase == "running" else 0.0
        return self._finish(duration_s=elapsed, weight_g=0.0, aborted=True)

    # -- HTTP payloads ---------------------------------------------------------

    def handle(self, method: str, path: str, body: Mapping[str, Any] | None) -> dict[str, Any]:
        """Answer one request of the grinder (JSON object; unknown paths get {})."""
        self.last_poll = self._clock()
        path = path.rstrip("/") or "/"
        method = method.upper()
        if method == "GET" and path == PATH_MACHINE:
            return self.identity()
        if method == "GET" and path == PATH_MAKO:
            return self.mako()
        if method == "POST" and path == PATH_BREWRATIO and body is not None:
            self.target_weight_g = _float(body.get("SYNC_BEVERAGE_WEIGHT"))
            return {}
        if method == "POST" and path == PATH_SCRIPTS_EXECUTE:
            self.start_shot()
            return {}
        return {}

    def identity(self) -> dict[str, Any]:
        """GET /api/v2/machine."""
        return {
            "MA_TYPE": 1,
            "MA_SUBTYPE": 0,
            "MA_SN": self.serial,
            "FW_VERSION_MAJOR": 4,
            "FW_VERSION_MINOR": 226,
            "ESP_FW_MAJOR": 3,
            "ESP_FW_MINOR": 87,
            "MA_MAX_AMPERE": 13,
            "MA_FIX_WATER_SUPPLY": 0,
            "BLE": 0,
            "MA_DELAY": -1,
        }

    def mako(self) -> dict[str, Any]:
        """GET /api/v2/mako: a ready, heated machine with a full tank, or off."""
        phase = self.phase
        if phase == "running":
            status = MachineStatus.ACTIVE_SERVING
            extraction = EXTRACTION_RUNNING_OR_FINISHED
            time_ms = max(0, round((self._clock() - self._phase_start) * 1000))
            volume = 0.0
        elif phase == "finishing":
            status = MachineStatus.ACTIVE_FINISHING
            extraction = (
                EXTRACTION_ABORTED if self._final_aborted else EXTRACTION_RUNNING_OR_FINISHED
            )
            time_ms = self._final_ms
            volume = self._final_weight
        else:
            status = MachineStatus.ON if self.powered else MachineStatus.OFF
            extraction = EXTRACTION_IDLE
            time_ms = 0
            volume = 0.0
        return {
            "REAL_EXTRACTION_TIME_MS": time_ms,
            "PU_SENS_FLOW_METER_VOLUME": volume,
            "PU_SENS_FLOW_METER_FLOWRATE": 0.0,
            "BG_SET_TEMP": 93.0,
            "BG_SENS_TEMP": 93.0,
            "TANK_LEVEL": 1,
            "script": "",
            "TIMESTAMP": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "MA_EXTRACTION_STATUS": extraction,
            "MA_STATUS": int(status),
        }
