"""Summarize time spent in address cells from a timestamped GPS track."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace

from quasi_hex_grid import QuasiHexGrid, TrackingEncoder

DEFAULT_MAX_GAP_SECONDS = 30.0
STOP_CONFIRM_SECONDS = 6.0
STOP_CONFIRM_RADIUS_M = 2.0
STOP_MAX_FIX_GAP_SECONDS = 3.0


@dataclass(frozen=True)
class GPSFix:
    timestamp_s: float
    lat: float
    lon: float
    accuracy_m: float = 5.0


@dataclass(frozen=True)
class StopAnchor:
    lat: float
    lon: float


@dataclass(frozen=True)
class AssignedFix:
    cell_index: int
    stable: bool
    elapsed_s: float
    after_gap: bool
    moving: bool = False
    anchored: bool = False


@dataclass(frozen=True)
class CellDwell:
    cell_index: int
    name: str
    dwell_seconds: float
    uncertain_seconds: float


@dataclass(frozen=True)
class DwellReport:
    fixes: int
    dwell_seconds: float
    uncertain_seconds: float
    skipped_gap_seconds: float
    transitions: int
    uncertain_transitions: int
    cells: tuple[CellDwell, ...]
    moving_seconds: float = 0.0
    anchored_seconds: float = 0.0


class _MotionDetector:
    """Look for sustained separation between short- and long-term positions."""

    def __init__(self, grid: QuasiHexGrid):
        self.grid = grid
        self.fast = self.slow = None
        self.accuracy = 0.0
        self.moving = False
        self.previous_evidence = False

    def _smooth(self, center, lat: float, lon: float, weight: float):
        old_lat, old_lon = center
        # Wrap the delta so two nearby points on opposite sides of 180° stay nearby.
        delta_lon = self.grid._wrap_longitude(lon - old_lon)
        return old_lat + weight * (lat - old_lat), old_lon + weight * delta_lon

    def update(self, fix: GPSFix, elapsed: float) -> bool:
        self.grid._row_index(fix.lat)
        lon = self.grid._wrap_longitude(fix.lon)
        if self.fast is None:
            self.fast = self.slow = (fix.lat, lon)
            self.accuracy = fix.accuracy_m
            return False

        fast_weight = -math.expm1(-elapsed / 1.5)
        slow_weight = -math.expm1(-elapsed / 8.0)
        self.fast = self._smooth(self.fast, fix.lat, lon, fast_weight)
        self.slow = self._smooth(self.slow, fix.lat, lon, slow_weight)
        self.accuracy += slow_weight * (fix.accuracy_m - self.accuracy)
        separation = self.grid._planar_distance_m(*self.slow, *self.fast)

        # Require two consecutive indications to start moving. The lower exit
        # threshold keeps the buffer from flip-flopping during a steady walk.
        evidence = separation >= max(2.5, 0.85 * self.accuracy)
        if self.moving:
            self.moving = separation >= max(1.5, 0.60 * self.accuracy)
        else:
            self.moving = evidence and self.previous_evidence
        self.previous_evidence = evidence
        return self.moving


def assign_fixes(
    grid: QuasiHexGrid,
    fixes: Iterable[GPSFix],
    *,
    max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS,
    adaptive: bool = True,
) -> Iterator[AssignedFix]:
    """Track one ordered trace, adapting the switch buffer and resetting across gaps."""
    if not math.isfinite(max_gap_seconds) or max_gap_seconds <= 0:
        raise ValueError("maximum gap must be finite and positive")

    tracker = TrackingEncoder(grid)
    detector = _MotionDetector(grid) if adaptive else None
    previous_time = None
    for number, fix in enumerate(fixes, start=1):
        if not math.isfinite(fix.timestamp_s):
            raise ValueError(f"fix {number}: timestamp must be finite")
        elapsed = 0.0
        if previous_time is not None:
            elapsed = fix.timestamp_s - previous_time
            if not math.isfinite(elapsed) or elapsed <= 0:
                raise ValueError(f"fix {number}: timestamps must increase with finite intervals")
        after_gap = elapsed > max_gap_seconds
        if after_gap:
            tracker.reset()
            if detector is not None:
                detector = _MotionDetector(grid)
        try:
            moving = detector.update(fix, elapsed) if detector is not None else False
            buffer = grid.hysteresis_meters * 0.25 if moving else None
            result = tracker.update(fix.lat, fix.lon, accuracy_m=fix.accuracy_m,
                                    hysteresis_meters=buffer)
        except ValueError as exc:
            raise ValueError(f"fix {number}: {exc}") from exc
        yield AssignedFix(result.cell_index, result.stable, elapsed, after_gap, moving)
        previous_time = fix.timestamp_s


def confirmed_stop_anchors(
    grid: QuasiHexGrid,
    fixes: Sequence[GPSFix],
    assignments: Sequence[AssignedFix],
    anchors: Iterable[StopAnchor],
) -> dict[int, StopAnchor]:
    """Match quiet runs to unique known locations after a repeatability check."""
    candidates = tuple(dict.fromkeys(anchors))
    for anchor in candidates:
        grid.lat_lon_to_cell_index(anchor.lat, anchor.lon)

    result = {}
    active_anchor = None
    start = 0
    confirmed = False
    recent: deque[GPSFix] = deque()
    for i, (fix, assignment) in enumerate(zip(fixes, assignments, strict=True)):
        anchor = None
        if not assignment.moving:
            radius = min(8.0, max(2.0, 2.0 * fix.accuracy_m))
            matches = [point for point in candidates
                       if grid._planar_distance_m(fix.lat, fix.lon, point.lat, point.lon) <= radius]
            if len(matches) == 1:
                anchor = matches[0]

        if anchor != active_anchor or assignment.after_gap or assignment.elapsed_s > STOP_MAX_FIX_GAP_SECONDS:
            if active_anchor is not None and confirmed:
                result.update(dict.fromkeys(range(start, i), active_anchor))
            active_anchor, start, confirmed = anchor, i, False
            recent.clear()

        if active_anchor is None or confirmed:
            continue

        recent.append(fix)
        while len(recent) >= 2 and fix.timestamp_s - recent[1].timestamp_s >= STOP_CONFIRM_SECONDS:
            recent.popleft()
        if len(recent) < 3 or fix.timestamp_s - recent[0].timestamp_s < STOP_CONFIRM_SECONDS:
            continue
        first = recent[0]
        confirmed = all(grid._planar_distance_m(first.lat, first.lon, point.lat, point.lon)
                        <= STOP_CONFIRM_RADIUS_M for point in recent)

    if active_anchor is not None and confirmed:
        result.update(dict.fromkeys(range(start, len(fixes)), active_anchor))
    return result


def dwell_by_cell(
    grid: QuasiHexGrid,
    fixes: Iterable[GPSFix],
    *,
    max_gap_seconds: float = DEFAULT_MAX_GAP_SECONDS,
    stop_anchors: Iterable[StopAnchor] = (),
) -> DwellReport:
    """Attribute each accepted interval to its starting fix's tracked cell."""
    dwell: dict[int, float] = defaultdict(float)
    uncertain: dict[int, float] = defaultdict(float)
    skipped = moving_seconds = anchored_seconds = 0.0
    transitions = uncertain_transitions = 0
    count = 0
    previous = None
    anchors = tuple(stop_anchors)
    if anchors:
        fixes = tuple(fixes)
        assigned = list(assign_fixes(grid, fixes, max_gap_seconds=max_gap_seconds))
        for index, anchor in confirmed_stop_anchors(grid, fixes, assigned, anchors).items():
            cell_index = grid.lat_lon_to_cell_index(anchor.lat, anchor.lon)
            assigned[index] = replace(assigned[index], cell_index=cell_index, anchored=True)
    else:
        assigned = assign_fixes(grid, fixes, max_gap_seconds=max_gap_seconds)
    for current in assigned:
        count += 1
        if current.after_gap:
            skipped += current.elapsed_s
        elif previous is not None:
            dwell[previous.cell_index] += current.elapsed_s
            if previous.moving:
                moving_seconds += current.elapsed_s
            if previous.anchored:
                anchored_seconds += current.elapsed_s
            if not previous.stable:
                uncertain[previous.cell_index] += current.elapsed_s
            if current.cell_index != previous.cell_index:
                transitions += 1
                if not previous.stable or not current.stable:
                    uncertain_transitions += 1
        previous = current

    cells = tuple(
        CellDwell(index, grid.cell_index_to_phrase_name(index), seconds, uncertain.get(index, 0.0))
        for index, seconds in sorted(dwell.items(), key=lambda item: (-item[1], item[0]))
    )
    return DwellReport(
        fixes=count,
        dwell_seconds=math.fsum(dwell.values()),
        uncertain_seconds=math.fsum(uncertain.values()),
        skipped_gap_seconds=skipped,
        transitions=transitions,
        uncertain_transitions=uncertain_transitions,
        cells=cells,
        moving_seconds=moving_seconds,
        anchored_seconds=anchored_seconds,
    )
