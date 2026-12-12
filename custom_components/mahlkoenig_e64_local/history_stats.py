"""Long-term statistics built from the grinder's whole history (no HA dependency).

Home Assistant only records sensor values from the moment an integration is
set up. The grinder's database, however, goes back to its first grind. This
module turns that history into hourly statistics series, which the integration
imports as external statistics (``mahlkoenig_e64_local:<serial>_<series>``).
Statistics cards can then show weeks and months from day one.

Two kinds of series:

* counters (sum): grinds, shots, grinds per type and per named recipe;
* measurements (mean/min/max per hour): In, Out, shot time, brew ratio,
  disc distance.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
import re

from .parser import GrinderData, HistoryPoint, type_label

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def slug(text: str) -> str:
    """Lower-case ASCII identifier part, e.g. "Double Shot Yocomo" -> "double_shot_yocomo"."""
    value = re.sub(r"[^a-z0-9]+", "_", text.lower().translate(_UMLAUTS)).strip("_")
    return value or "unbenannt"


@dataclass(frozen=True, slots=True)
class ShotFilter:
    """Which shots count in the statistics.

    The scale marks virtually every shot as valid, including aborted ones
    (e.g. 1.4 g in 5 s) or a scale left running (94 g at a 44 g target).
    """

    min_out_g: float = 15
    min_shot_time_s: float = 10
    max_out_percent: float = 200

    def accepts(self, point: HistoryPoint) -> bool:
        """True for a plausible shot."""
        if point.yield_g is None or not point.shot_valid:
            return False
        if point.yield_g < self.min_out_g:
            return False
        if point.shot_time_s is not None and point.shot_time_s < self.min_shot_time_s:
            return False
        return not (
            point.target_yield_g
            and self.max_out_percent > 0
            and point.yield_g > point.target_yield_g * self.max_out_percent / 100
        )


@dataclass(slots=True)
class Series:
    """One statistics series: metadata plus hourly rows."""

    object_id: str  # part after "<domain>:"
    name: str
    unit: str | None
    unit_class: str | None
    has_sum: bool
    rows: list[dict] = field(default_factory=list)


def _hour(time: datetime) -> datetime:
    return time.replace(minute=0, second=0, microsecond=0)


def _counter(object_id: str, name: str, points: Iterable[HistoryPoint]) -> Series:
    """Cumulative count per hour (state and sum are the running total)."""
    series = Series(object_id, name, None, None, has_sum=True)
    for total, point in enumerate(points, start=1):
        start = _hour(point.time)
        if series.rows and series.rows[-1]["start"] == start:
            series.rows[-1]["state"] = series.rows[-1]["sum"] = total
        else:
            series.rows.append({"start": start, "state": total, "sum": total})
    return series


def _measurement(
    object_id: str,
    name: str,
    unit: str | None,
    unit_class: str | None,
    points: Iterable[HistoryPoint],
    value: Callable[[HistoryPoint], float | None],
) -> Series:
    """Mean, minimum and maximum per hour of the hours that have values."""
    series = Series(object_id, name, unit, unit_class, has_sum=False)
    hours: dict[datetime, list[float]] = {}
    for point in points:
        if (v := value(point)) is not None:
            hours.setdefault(_hour(point.time), []).append(v)
    for start, values in hours.items():
        series.rows.append(
            {
                "start": start,
                "mean": round(sum(values) / len(values), 3),
                "min": min(values),
                "max": max(values),
            }
        )
    return series


def build_series(
    data: GrinderData, serial: str, shot_filter: ShotFilter | None = None
) -> list[Series]:
    """All series for one grinder.

    Grinds count completely; shots (counter and measurements) only if the
    filter accepts them.
    """
    shot_filter = shot_filter or ShotFilter()
    prefix = slug(serial)
    points = sorted(data.history, key=lambda p: p.time)
    shots = [p for p in points if shot_filter.accepts(p)]
    result = [
        _counter(f"{prefix}_grinds", "Mahlungen", points),
        _counter(f"{prefix}_shots", "Shots", shots),
    ]
    for recipe_type in sorted({p.recipe_type or "?" for p in points}):
        label = type_label(recipe_type)
        result.append(
            _counter(
                f"{prefix}_type_{slug(label)}",
                f"Mahlungen {label}",
                [p for p in points if (p.recipe_type or "?") == recipe_type],
            )
        )
    # Named recipes only: a name is the user's statement that segments belong
    # together; unnamed segments change their label when the slot changes.
    for name in sorted(set(data.segment_names.values())):
        keys = {k for k, v in data.segment_names.items() if v == name}
        result.append(
            _counter(
                f"{prefix}_recipe_{slug(name)}",
                f"Mahlungen {name}",
                [p for p in points if p.segment_key in keys],
            )
        )
    result += [
        _measurement(f"{prefix}_in", "In", "g", "mass", shots, lambda p: p.dose_g),
        _measurement(f"{prefix}_out", "Out", "g", "mass", shots, lambda p: p.yield_g),
        _measurement(
            f"{prefix}_shot_time",
            "Extraktionszeit",
            "s",
            "duration",
            shots,
            lambda p: p.shot_time_s,
        ),
        _measurement(f"{prefix}_ratio", "Brew Ratio", None, None, shots, lambda p: p.ratio),
        _measurement(
            f"{prefix}_disc_distance",
            "Scheibenabstand",
            "µm",
            None,
            points,
            lambda p: p.disc_distance_um,
        ),
    ]
    return [s for s in result if s.rows]


def signature(data: GrinderData, shot_filter: ShotFilter | None = None) -> tuple:
    """Changes whenever the series would change (new grind or shot, names, filter)."""
    last = data.history[-1] if data.history else None
    return (
        shot_filter,
        len(data.history),
        last.time if last else None,
        last.yield_g if last else None,
        tuple(sorted(data.segment_names.items())),
    )
