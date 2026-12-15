"""Grind-by-Sync with a scale in Home Assistant (Home Assistant side).

Runs a small HTTP server that answers the grinder's Xenia polls (state
machine in xenia.py) and measures each shot with a weight sensor and,
optionally, the scale's timer (shot_detector.py). When the grinder's rotary
knob is pressed, or the scale's timer starts, the measurement starts; when the
shot is over, time and
weight are handed to the grinder, which then adjusts its burrs itself.

Only the grinder may talk to the server: requests from other addresses and
from browsers are refused.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import contextlib
from datetime import UTC, datetime, timedelta
import ipaddress
import json
import logging
import socket
import time
from typing import TYPE_CHECKING, Any
import urllib.parse

from aiohttp import web

from homeassistant.const import CONF_HOST, STATE_ON, UnitOfMass
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)

from .const import DOMAIN, ISSUE_GBS_PORT
from .shot_detector import DetectedShot, ShotDetector
from .xenia import (
    MAX_BODY_BYTES,
    PATH_BREWRATIO,
    PATH_MACHINE,
    PATH_MAKO,
    PATH_SCRIPTS_EXECUTE,
    ReportedShot,
    XeniaMachine,
)

if TYPE_CHECKING:
    from .coordinator import E64ConfigEntry

_LOGGER = logging.getLogger(__name__)

POLL_PATHS = frozenset({PATH_MACHINE, PATH_MAKO})

CHECK_INTERVAL = timedelta(seconds=1)
STATUS_INTERVAL = timedelta(seconds=15)
# A shot measured without a knob press can still be claimed by a knob press
# this long after it ended ...
LATE_KNOB_S = 120.0
# A measured yield outside this share of the target weight is a scale error
# (re-tare, cup lifted early, Bluetooth gap), not a shot to adjust from.
PLAUSIBLE_MIN = 0.5
PLAUSIBLE_MAX = 2.0
# ... and is then replayed in real time: the machine shows "serving" for the
# shot's duration before reporting it. A short replay (4 s) was stored by the
# grinder as a valid brew but did not move the burrs.
MIN_REPLAY_S = 4.0

_TO_GRAMS = {UnitOfMass.GRAMS: 1.0, UnitOfMass.KILOGRAMS: 1000.0, UnitOfMass.OUNCES: 28.3495}


def _grams(state: Any) -> float | None:
    if state is None:
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    unit = state.attributes.get("unit_of_measurement") or UnitOfMass.GRAMS
    factor = _TO_GRAMS.get(unit)
    return value * factor if factor else None


def _timer(state: Any) -> bool | None:
    if state is None or state.state not in ("on", "off"):
        return None
    return state.state == STATE_ON


class E64GrindBySync:
    """Emulated machine, HTTP server and shot measurement for one grinder."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: E64ConfigEntry,
        *,
        port: int,
        weight_entity: str,
        timer_entity: str | None,
        machine_entity: str | None = None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.port = port
        self.weight_entity = weight_entity
        self.timer_entity = timer_entity
        self.machine_entity = machine_entity
        self.machine = XeniaMachine()
        self.detector = ShotDetector()
        self.last_detected: DetectedShot | None = None
        # Shot started by the scale timer, not claimed by a knob press yet.
        self._started_by_timer = False
        self._unclaimed: tuple[DetectedShot, float] | None = None
        self.server_running = False
        self._runner: web.AppRunner | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._check_unsub: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []
        # Requests other than the regular polls (brewratio, knob, unknown paths).
        self.recent_requests: deque[dict[str, str]] = deque(maxlen=10)
        self._allowed: set[str] = set()

    # -- listeners for entities ----------------------------------------------

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Entities register here to be told about changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _async_status_tick(self, _now: Any) -> None:
        # A @callback runs in the event loop; a plain lambda would run in a
        # worker thread and write entity states from there.
        self._notify()

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    # -- start / stop ------------------------------------------------------------

    async def _async_resolve_grinder(self) -> None:
        host = self.entry.data[CONF_HOST]
        try:
            self._allowed = {str(ipaddress.ip_address(host))}
            return
        except ValueError:
            pass
        try:
            infos = await self.hass.loop.getaddrinfo(host, None, family=socket.AF_INET)
        except OSError as err:
            _LOGGER.warning("Cannot resolve grinder address %s: %s", host, err)
            self._allowed = set()
            return
        self._allowed = {info[4][0] for info in infos}

    async def async_start(self) -> None:
        """Start the server and listen to the scale."""
        await self._async_resolve_grinder()
        app = web.Application(client_max_size=MAX_BODY_BYTES)
        app.router.add_route("*", "/{tail:.*}", self._handle)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "0.0.0.0", self.port).start()  # noqa: S104 - the grinder must reach it
        except OSError as err:
            await runner.cleanup()
            _LOGGER.warning("Grind-by-Sync: port %s not available: %s", self.port, err)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"{ISSUE_GBS_PORT}_{self.entry.entry_id}",
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ISSUE_GBS_PORT,
                translation_placeholders={"title": self.entry.title, "port": str(self.port)},
            )
        else:
            self._runner = runner
            self.server_running = True
            ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_GBS_PORT}_{self.entry.entry_id}")
        # Refresh the status sensor now and then: "not connected" has no event of its own.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._async_status_tick, STATUS_INTERVAL)
        )
        if self.machine_entity:
            self._update_powered()
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [self.machine_entity], self._async_machine_changed
                )
            )
        entities = [self.weight_entity] + ([self.timer_entity] if self.timer_entity else [])
        self._unsubs.append(
            async_track_state_change_event(self.hass, entities, self._async_scale_changed)
        )

    @callback
    def set_manual_power(self, on: bool) -> None:
        """Xenia switch of the integration (used when no machine entity is set)."""
        if not self.machine_entity:
            self.machine.powered = on
            self._notify()

    def _update_powered(self) -> None:
        # Only an explicit "off" switches the Xenia off; unknown or unavailable
        # (e.g. a sleepy plug) keeps it on so Grind-by-Sync is never blocked.
        state = self.hass.states.get(self.machine_entity) if self.machine_entity else None
        self.machine.powered = state is None or state.state != "off"

    @callback
    def _async_machine_changed(self, _event: Event[EventStateChangedData]) -> None:
        self._update_powered()
        self._notify()

    async def async_stop(self) -> None:
        """Stop everything."""
        self._stop_checks()
        while self._unsubs:
            self._unsubs.pop()()
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
        self.server_running = False

    # -- HTTP --------------------------------------------------------------------

    def _refresh_allowed(self) -> None:
        """Follow an IP change of the grinder (the coordinator updates the host)."""
        host = self.entry.data[CONF_HOST]
        with contextlib.suppress(ValueError):
            self._allowed.add(str(ipaddress.ip_address(host)))

    async def _handle(self, request: web.Request) -> web.Response:
        self._refresh_allowed()
        if request.remote not in self._allowed:
            return web.Response(status=403)
        if "Origin" in request.headers or "Sec-Fetch-Site" in request.headers:
            return web.Response(status=403)
        try:
            raw = await request.read()
        except web.HTTPRequestEntityTooLarge:
            return web.Response(status=413)
        body: dict[str, Any] | None = None
        text = raw.decode("utf-8", errors="replace") if raw else ""
        if text:
            try:
                parsed: Any = json.loads(text)
            except json.JSONDecodeError:
                # Not JSON: maybe form-encoded (a=1&b=2).
                parsed = {k: v[-1] for k, v in urllib.parse.parse_qs(text).items()} or None
            body = parsed if isinstance(parsed, dict) else None
        if not (request.method == "GET" and request.path.rstrip("/") in POLL_PATHS):
            # Everything but the 2-s polls is rare and worth seeing.
            self.recent_requests.appendleft(
                {
                    "time": datetime.now(UTC).isoformat(timespec="seconds"),
                    "method": request.method,
                    "path": request.path,
                    "body": "".join(ch for ch in text[:300] if ch.isprintable()),
                }
            )
            _LOGGER.info(
                "Grind-by-Sync: %s %s from grinder, body %r",
                request.method,
                request.path,
                text[:300],
            )
        was_connected = self.machine.connected
        phase_before = self.machine.phase
        answer = self.machine.handle(request.method, request.path, body)
        if request.path.rstrip("/") == PATH_BREWRATIO:
            # New Grind-by-Sync grind: an older unclaimed shot is stale.
            self._unclaimed = None
        if request.path.rstrip("/") == PATH_SCRIPTS_EXECUTE and self.detector.active:
            # Knob pressed during a shot the scale timer started: the grinder
            # takes this shot, nothing to keep for later.
            self._started_by_timer = False
        if self.machine.phase == "running" and phase_before != "running":
            unclaimed = self._unclaimed
            self._unclaimed = None
            if unclaimed and time.monotonic() - unclaimed[1] <= LATE_KNOB_S:
                # Knob pressed after a shot the scale already measured: hand
                # that shot to the grinder instead of measuring a new one.
                self._async_report_late(unclaimed[0])
            else:
                self._async_shot_started()
        if not was_connected or self.machine.phase != phase_before:
            self._notify()
        return web.json_response(answer)

    # -- shot measurement --------------------------------------------------------

    @callback
    def _async_report_late(self, shot: DetectedShot) -> None:
        _LOGGER.debug("Grind-by-Sync: knob pressed after the shot, reporting %s", shot)

        @callback
        def _report(_now: Any) -> None:
            self._unsubs.remove(cancel)
            if self.machine.phase != "running" or self.detector.active:
                return
            self.machine.report_shot(shot.duration_s, shot.weight_g)
            self._notify()

        cancel = async_call_later(self.hass, max(MIN_REPLAY_S, shot.duration_s), _report)
        self._unsubs.append(cancel)

    @callback
    def _async_shot_started(self, *, timer_running: bool = False) -> None:
        self._started_by_timer = timer_running
        weight = _grams(self.hass.states.get(self.weight_entity))
        self.detector.start(time.monotonic(), weight, timer_running=timer_running)
        if self._check_unsub is None:
            self._check_unsub = async_track_time_interval(
                self.hass, self._async_check, CHECK_INTERVAL
            )
        _LOGGER.debug("Grind-by-Sync shot started (scale %s g)", weight)

    def _stop_checks(self) -> None:
        if self._check_unsub is not None:
            self._check_unsub()
            self._check_unsub = None

    @callback
    def _async_scale_changed(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if not self.detector.active:
            if (
                event.data["entity_id"] == self.timer_entity
                and _timer(state)
                and not _timer(event.data["old_state"])
                and self.machine.connected
                and self.machine.phase == "idle"
            ):
                # Shot started at the machine without a knob press: the scale
                # timer marks the start, and the grinder sees "serving".
                self.machine.start_shot()
                self._async_shot_started(timer_running=True)
                self._notify()
            return
        now = time.monotonic()
        if event.data["entity_id"] == self.weight_entity:
            shot = self.detector.update_weight(now, _grams(state))
        else:
            shot = self.detector.update_timer(now, _timer(state))
        if shot:
            self._async_finish(shot)

    @callback
    def _async_check(self, _now: Any) -> None:
        if self.machine.phase != "running":
            # Shot ended on the grinder side (timeout) or was never measured.
            self.detector.cancel()
            self._stop_checks()
            self._notify()
            return
        shot = self.detector.check(time.monotonic())
        if shot:
            self._async_finish(shot)

    @callback
    def _async_finish(self, shot: DetectedShot) -> None:
        self._stop_checks()
        self.last_detected = shot
        if self._started_by_timer and shot.ended_by != "timeout":
            # The grinder only takes a shot after its knob was pressed; keep it
            # in case the knob is pressed now.
            self._unclaimed = (shot, time.monotonic())
        target = self.machine.target_weight_g
        implausible = bool(target) and not (
            PLAUSIBLE_MIN * target <= shot.weight_g <= PLAUSIBLE_MAX * target
        )
        if implausible:
            _LOGGER.warning(
                "Grind-by-Sync: %.1f g measured for a %.0f g target, shot not "
                "reported so the grinder keeps its setting",
                shot.weight_g,
                target,
            )
            self._unclaimed = None
        if shot.ended_by == "timeout" or implausible:
            reported = self.machine.abort_shot()
        else:
            reported = self.machine.report_shot(shot.duration_s, shot.weight_g)
        _LOGGER.debug("Grind-by-Sync shot reported: %s (%s)", reported, shot.ended_by)
        self._notify()

    @callback
    def async_abort(self) -> ReportedShot | None:
        """Abort a running shot by hand (grinder does not adjust)."""
        if self.machine.phase != "running":
            return None
        self.detector.cancel()
        self._stop_checks()
        shot = self.machine.abort_shot()
        self._notify()
        return shot
