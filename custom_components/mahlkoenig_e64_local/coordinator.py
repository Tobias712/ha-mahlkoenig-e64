"""Data update coordinator for the Mahlkönig E64 WS (local) integration.

Downloads are kept as rare as possible because every download makes the
grinder export its complete database (see README). Depending on the options a
download is triggered by

* a power-measuring smart plug (grind detected -> follow-up downloads),
* a motion sensor in the room (motion -> follow-up downloads), or
* a fixed interval.

In both trigger modes a slow safety interval catches anything that was missed,
and downloads are never closer together than ``MIN_DOWNLOAD_SPACING``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import DeviceInfo, E64AuthError, E64CertificateError, E64Client, E64Error
from .cloud_coordinator import E64CloudCoordinator
from .const import (
    CONDITION_GRACE,
    CONF_CONDITION_ENTITY,
    CONF_KNOWN_SEGMENTS,
    CONF_MAX_OUT_PERCENT,
    CONF_MIN_DURATION,
    CONF_MIN_OUT,
    CONF_MIN_SHOT_TIME,
    CONF_MOTION_ENTITY,
    CONF_POWER_ENTITY,
    CONF_POWER_THRESHOLD,
    CONF_SAFETY_INTERVAL,
    CONF_SCAN_INTERVAL,
    CONF_SEGMENT_NAMES,
    CONF_TRIGGER_MODE,
    DEFAULT_MACHINE_MIN_DURATION,
    DEFAULT_MACHINE_THRESHOLD,
    DEFAULT_MAX_OUT_PERCENT,
    DEFAULT_MIN_DURATION,
    DEFAULT_MIN_OUT,
    DEFAULT_MIN_SHOT_TIME,
    DEFAULT_POWER_THRESHOLD,
    DEFAULT_SAFETY_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEVICE_INFO_REFRESH,
    DOMAIN,
    ISSUE_CERT_CHANGED,
    ISSUE_RECIPE_CHANGED,
    ISSUE_SCHEMA_INCOMPATIBLE,
    ISSUE_SCHEMA_UNKNOWN,
    KNOWN_SCHEMA_VERSIONS,
    MIN_DOWNLOAD_SPACING,
    MOTION_FOLLOW_UPS,
    POWER_FOLLOW_UPS,
    TRIGGER_INTERVAL,
    TRIGGER_MACHINE,
    TRIGGER_MOTION,
    TRIGGER_POWER,
)
from .detector import Action, SustainedLoadDetector
from .gbs import E64GrindBySync
from .history_stats import ShotFilter, build_series, signature
from .parser import DatabaseError, GrinderData, SchemaError, parse_database

_LOGGER = logging.getLogger(__name__)

# Ignore further motion for this long after a motion trigger was accepted;
# the follow-up downloads already cover that period.
MOTION_COOLDOWN = timedelta(minutes=10)


@dataclass(slots=True)
class E64RuntimeData:
    """Objects kept for one config entry."""

    session: aiohttp.ClientSession
    client: E64Client
    coordinator: E64Coordinator
    cloud: E64CloudCoordinator | None = None
    gbs: E64GrindBySync | None = None


type E64ConfigEntry = ConfigEntry[E64RuntimeData]


class E64Coordinator(DataUpdateCoordinator[GrinderData]):
    """Download and parse the grinder database when needed."""

    config_entry: E64ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: E64ConfigEntry,
        client: E64Client,
        device_info: DeviceInfo,
    ) -> None:
        options = entry.options
        self.trigger_mode: str = options.get(CONF_TRIGGER_MODE, TRIGGER_INTERVAL)
        if self.trigger_mode == TRIGGER_INTERVAL:
            interval = timedelta(seconds=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        else:
            interval = timedelta(hours=options.get(CONF_SAFETY_INTERVAL, DEFAULT_SAFETY_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=interval,
        )
        self.client = client
        self.device_info = device_info
        self.device_info_updated = dt_util.utcnow()
        self.last_download: datetime | None = None
        self.download_count = 0
        self._scheduled: dict[datetime, CALLBACK_TYPE] = {}
        self._trigger_unsubs: list[CALLBACK_TYPE] = []
        self._last_motion_trigger: datetime | None = None
        self._condition_entity: str | None = None
        self._stats_signature: tuple | None = None
        self._stats_ids: set[str] = set()
        # Segments that appeared with the latest refresh (read by the event entity)
        self.new_segments: list[str] = []

    # ------------------------------------------------------------------ data
    async def _async_update_data(self) -> GrinderData:
        now = dt_util.utcnow()
        if (
            self.data is not None
            and self.last_download is not None
            and now - self.last_download < MIN_DOWNLOAD_SPACING
        ):
            # Protect the grinder: keep the current data instead of downloading.
            return self.data

        try:
            raw = await self.client.async_download_database()
        except E64AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except E64CertificateError as err:
            self._create_issue(ISSUE_CERT_CHANGED, ir.IssueSeverity.ERROR)
            raise UpdateFailed(
                "The grinder presented a different TLS certificate; reconfigure the "
                "integration if this is expected"
            ) from err
        except E64Error as err:
            raise UpdateFailed(str(err)) from err

        self.last_download = now
        self.download_count += 1
        self._delete_issue(ISSUE_CERT_CHANGED)

        since = dt_util.start_of_local_day()
        try:
            data = await self.hass.async_add_executor_job(parse_database, raw, since)
        except SchemaError as err:
            self._create_issue(
                ISSUE_SCHEMA_INCOMPATIBLE, ir.IssueSeverity.ERROR, {"details": str(err)}
            )
            raise UpdateFailed(str(err)) from err
        except DatabaseError as err:
            # Most likely a copy taken while the grinder was writing; keep the
            # previous values and retry with the next download.
            raise UpdateFailed(f"Unusable database copy: {err}") from err
        self._delete_issue(ISSUE_SCHEMA_INCOMPATIBLE)
        data.segment_names = segment_names_from_options(self.config_entry.options)
        self._check_new_segments(data)

        if data.schema_version is not None and data.schema_version not in KNOWN_SCHEMA_VERSIONS:
            self._create_issue(
                ISSUE_SCHEMA_UNKNOWN,
                ir.IssueSeverity.WARNING,
                {"version": str(data.schema_version)},
            )
        else:
            self._delete_issue(ISSUE_SCHEMA_UNKNOWN)

        await self._async_maybe_refresh_device_info(now)
        self._async_import_statistics(data)
        return data

    @callback
    def _async_import_statistics(self, data: GrinderData) -> None:
        """Import the whole history as external statistics (when it changed).

        Home Assistant records sensor values only from setup on; this fills
        statistics cards with everything the grinder has stored.
        """
        if "recorder" not in self.hass.config.components:
            return
        shot_filter = shot_filter_from_options(self.config_entry.options)
        sig = signature(data, shot_filter)
        if sig == self._stats_signature:
            return
        # Imported here: the recorder is optional (after_dependencies).
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.models import (
            StatisticData,
            StatisticMeanType,
            StatisticMetaData,
        )
        from homeassistant.components.recorder.statistics import (
            async_add_external_statistics,
        )

        try:
            all_series = build_series(data, self.device_identifier, shot_filter)
            ids = {f"{DOMAIN}:{series.object_id}" for series in all_series}
            # Importing only overwrites the hours it contains. Clear first, so
            # hours that no longer have values (filtered shots, renamed
            # recipes) disappear. The recorder runs both tasks in order.
            get_instance(self.hass).async_clear_statistics(sorted(ids | self._stats_ids))
            for series in all_series:
                metadata = StatisticMetaData(
                    source=DOMAIN,
                    statistic_id=f"{DOMAIN}:{series.object_id}",
                    name=f"{self.config_entry.title} {series.name}",
                    unit_of_measurement=series.unit,
                    unit_class=series.unit_class,
                    has_sum=series.has_sum,
                    mean_type=StatisticMeanType.NONE
                    if series.has_sum
                    else StatisticMeanType.ARITHMETIC,
                )
                async_add_external_statistics(
                    self.hass, metadata, [StatisticData(**row) for row in series.rows]
                )
        except Exception:  # statistics must never break the data update
            _LOGGER.warning("Could not import the grinder history as statistics", exc_info=True)
            return
        self._stats_signature = sig
        self._stats_ids = ids
        _LOGGER.debug("Imported %s grinds as statistics", len(data.history))

    async def _async_maybe_refresh_device_info(self, now: datetime) -> None:
        """Keep the firmware version in the device registry up to date."""
        if now - self.device_info_updated < DEVICE_INFO_REFRESH:
            return
        self.device_info_updated = now
        try:
            info = await self.client.async_get_device_info()
        except E64Error as err:
            _LOGGER.debug("Could not refresh device info: %s", err)
            return
        self.device_info = info
        registry = dr.async_get(self.hass)
        device = registry.async_get_device(identifiers={(DOMAIN, self.device_identifier)})
        if device and info.firmware and device.sw_version != info.firmware:
            registry.async_update_device(device.id, sw_version=info.firmware)

    def seconds_until_download_allowed(self) -> int:
        """Seconds until the next download is allowed (0 = now)."""
        if self.last_download is None:
            return 0
        left = (self.last_download + MIN_DOWNLOAD_SPACING - dt_util.utcnow()).total_seconds()
        return max(0, int(left + 0.999))

    @property
    def device_identifier(self) -> str:
        """Identifier used for the device registry."""
        return self.config_entry.unique_id or self.config_entry.entry_id

    # -------------------------------------------------------------- triggers
    @callback
    def async_setup_triggers(self) -> None:
        """Start listening to the configured trigger entity."""
        options = self.config_entry.options
        self._condition_entity = options.get(CONF_CONDITION_ENTITY) or None
        if self.trigger_mode in (TRIGGER_POWER, TRIGGER_MACHINE) and (
            entity := options.get(CONF_POWER_ENTITY)
        ):
            machine = self.trigger_mode == TRIGGER_MACHINE
            detector = SustainedLoadDetector(
                threshold_w=float(
                    options.get(
                        CONF_POWER_THRESHOLD,
                        DEFAULT_MACHINE_THRESHOLD if machine else DEFAULT_POWER_THRESHOLD,
                    )
                ),
                min_duration_s=float(
                    options.get(
                        CONF_MIN_DURATION,
                        DEFAULT_MACHINE_MIN_DURATION if machine else DEFAULT_MIN_DURATION,
                    )
                ),
            )
            self._trigger_unsubs.append(
                async_track_state_change_event(
                    self.hass, [entity], self._power_listener(entity, detector)
                )
            )
        elif self.trigger_mode == TRIGGER_MOTION and (entity := options.get(CONF_MOTION_ENTITY)):
            self._trigger_unsubs.append(
                async_track_state_change_event(self.hass, [entity], self._handle_motion)
            )

    def _condition_ok(self) -> bool:
        """True without a condition, or if its entity is on or was on recently."""
        if not self._condition_entity:
            return True
        state = self.hass.states.get(self._condition_entity)
        if state is None:
            return True  # entity missing: do not block the downloads
        if state.state == STATE_ON:
            return True
        return dt_util.utcnow() - state.last_changed < CONDITION_GRACE

    def _power_listener(
        self, entity_id: str, detector: SustainedLoadDetector
    ) -> Callable[[Event[EventStateChangedData]], None]:
        cancel_check: CALLBACK_TYPE | None = None

        def _fire(reason: str) -> None:
            if self._condition_ok():
                _LOGGER.debug("Load detected (%s), scheduling downloads", reason)
                self._schedule_downloads(POWER_FOLLOW_UPS)
            else:
                _LOGGER.debug("Load detected (%s) but condition not met", reason)

        @callback
        def _check(_now: datetime) -> None:
            nonlocal cancel_check
            cancel_check = None
            # Re-read the state: a plug that reports only on change may not
            # have sent a new value while the load stayed on.
            current = _as_float(self.hass.states.get(entity_id))
            now = dt_util.utcnow()
            if detector.update(current, now) == Action.TRIGGER or detector.check(now):
                _fire("sustained")

        @callback
        def _handle(event: Event[EventStateChangedData]) -> None:
            nonlocal cancel_check
            action = detector.update(_as_float(event.data["new_state"]), dt_util.utcnow())
            if action == Action.TRIGGER:
                _fire("power")
            elif action == Action.SCHEDULE_CHECK:
                if cancel_check:
                    cancel_check()
                cancel_check = async_call_later(self.hass, detector.min_duration_s, _check)
            elif action == Action.CANCEL_CHECK and cancel_check:
                cancel_check()
                cancel_check = None

        def _stop() -> None:
            if cancel_check:
                cancel_check()

        self._trigger_unsubs.append(_stop)
        return _handle

    @callback
    def _handle_motion(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        old_state = event.data["old_state"]
        if new_state is None or new_state.state != STATE_ON:
            return
        if old_state is not None and old_state.state == STATE_ON:
            return
        if not self._condition_ok():
            return
        now = dt_util.utcnow()
        if self._last_motion_trigger and now - self._last_motion_trigger < MOTION_COOLDOWN:
            return
        self._last_motion_trigger = now
        _LOGGER.debug("Motion detected, scheduling downloads")
        self._schedule_downloads(MOTION_FOLLOW_UPS)

    @callback
    def _schedule_downloads(self, delays: Iterable[int]) -> None:
        now = dt_util.utcnow()
        for delay in delays:
            when = now + timedelta(seconds=delay)
            if any(abs(when - other) < MIN_DOWNLOAD_SPACING for other in self._scheduled):
                continue
            self._scheduled[when] = async_track_point_in_utc_time(
                self.hass, self._async_scheduled_download, when
            )

    async def _async_scheduled_download(self, now: datetime) -> None:
        for when in [w for w in self._scheduled if w <= now]:
            self._scheduled.pop(when)
        await self.async_refresh()

    @property
    def next_scheduled_download(self) -> datetime | None:
        """Earliest pending triggered download."""
        return min(self._scheduled, default=None)

    @callback
    def async_stop_triggers(self) -> None:
        """Stop listeners and pending downloads."""
        for unsub in self._trigger_unsubs:
            unsub()
        self._trigger_unsubs.clear()
        for unsub in self._scheduled.values():
            unsub()
        self._scheduled.clear()

    # ------------------------------------------------------- recipe changes
    def _check_new_segments(self, data: GrinderData) -> None:
        """Report recipe segments that appeared since the last refresh.

        On the first run every existing segment counts as known, so only real
        changes made later on the grinder lead to a repair issue.
        """
        entry = self.config_entry
        known = entry.options.get(CONF_KNOWN_SEGMENTS)
        if known is None:
            self.new_segments = []
            self._save_known(list(data.segments))
            return
        self.new_segments = [k for k in data.segments if k not in known]
        if not self.new_segments:
            return
        for key in self.new_segments:
            if key in data.segment_names:
                continue
            segment = data.segments[key]
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"{ISSUE_RECIPE_CHANGED}_{entry.entry_id}_{key}",
                is_fixable=True,
                is_persistent=True,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_RECIPE_CHANGED,
                translation_placeholders={
                    "title": entry.title,
                    "recipe": segment.default_label(current=True),
                },
                data={"entry_id": entry.entry_id, "segment": key},
            )
        self._save_known([*known, *self.new_segments])

    def _save_known(self, keys: list[str]) -> None:
        options = {**self.config_entry.options, CONF_KNOWN_SEGMENTS: sorted(set(keys))}
        self.hass.config_entries.async_update_entry(self.config_entry, options=options)

    # ---------------------------------------------------------------- issues
    def _issue_id(self, issue: str) -> str:
        return f"{issue}_{self.config_entry.entry_id}"

    def _create_issue(
        self,
        issue: str,
        severity: ir.IssueSeverity,
        placeholders: dict[str, str] | None = None,
    ) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(issue),
            is_fixable=False,
            severity=severity,
            translation_key=issue,
            translation_placeholders={"title": self.config_entry.title, **(placeholders or {})},
        )

    def _delete_issue(self, issue: str) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(issue))


def segment_names_from_options(options: Mapping[str, Any]) -> dict[str, str]:
    """Return the user's recipe names keyed by segment."""
    return {
        str(key): value.strip()
        for key, value in (options.get(CONF_SEGMENT_NAMES) or {}).items()
        if isinstance(value, str) and value.strip()
    }


def _as_float(state: object) -> float | None:
    """Return a power state in W (kW sensors are converted)."""
    value = getattr(state, "state", None)
    if value in (None, STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    attributes = getattr(state, "attributes", {}) or {}
    if attributes.get("unit_of_measurement") == "kW":
        number *= 1000
    return number


def shot_filter_from_options(options: Mapping[str, Any]) -> ShotFilter:
    """Plausibility filter for shots in the statistics, from the options."""
    return ShotFilter(
        min_out_g=float(options.get(CONF_MIN_OUT, DEFAULT_MIN_OUT)),
        min_shot_time_s=float(options.get(CONF_MIN_SHOT_TIME, DEFAULT_MIN_SHOT_TIME)),
        max_out_percent=float(options.get(CONF_MAX_OUT_PERCENT, DEFAULT_MAX_OUT_PERCENT)),
    )
