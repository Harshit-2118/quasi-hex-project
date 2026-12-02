"""Summarize time spent in address cells from a timestamped GPS track."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from statistics import median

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
    stop_recovered: bool = False
    bias_corrected: bool = False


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
    uncertain_stopped_seconds: float = 0.0
    bias_corrected_seconds: float = 0.0
    stop_recoveries: int = 0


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
    refine_stops: bool = True,
) -> Iterator[AssignedFix]:
    """Track one ordered trace, adapting the switch buffer and resetting across gaps."""
    if not math.isfinite(max_gap_seconds) or max_gap_seconds <= 0:
        raise ValueError("maximum gap must be finite and positive")

    tracker = TrackingEncoder(grid)
    detector = _MotionDetector(grid) if adaptive else None
    previous_time = None
    quiet: deque[GPSFix] = deque()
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
            quiet.clear()
            if detector is not None:
                detector = _MotionDetector(grid)
        try:
            moving = detector.update(fix, elapsed) if detector is not None else False
            grid._validate_accuracy(fix.accuracy_m)
            recovered = False
            if adaptive and refine_stops:
                if moving or elapsed > STOP_MAX_FIX_GAP_SECONDS:
                    quiet.clear()
                if not moving:
                    quiet.append(fix)
                    if _quiet_window(grid, quiet):
                        cells = {grid.lat_lon_to_cell_index(point.lat, point.lon) for point in quiet}
                        precise = all(grid._distance_to_cell_boundary(
                            point.lat, point.lon, *grid._locate(point.lat, point.lon),
                        ) >= point.accuracy_m for point in quiet)
                        if len(cells) == 1 and precise and tracker.current_cell_index not in cells:
                            tracker.reset()
                            recovered = True
            buffer = grid.hysteresis_meters * 0.25 if moving else None
            result = tracker.update(fix.lat, fix.lon, accuracy_m=fix.accuracy_m,
                                    hysteresis_meters=buffer)
        except ValueError as exc:
            raise ValueError(f"fix {number}: {exc}") from exc
        yield AssignedFix(result.cell_index, result.stable, elapsed, after_gap, moving,
                          stop_recovered=recovered)
        previous_time = fix.timestamp_s


def _quiet_window(grid, recent):
    """Keep six seconds of quiet fixes; never infer an absolute bias from them."""
    now = recent[-1]
    while len(recent) >= 2 and now.timestamp_s - recent[1].timestamp_s >= STOP_CONFIRM_SECONDS:
        recent.popleft()
    return (len(recent) >= 3
            and now.timestamp_s - recent[0].timestamp_s >= STOP_CONFIRM_SECONDS
            and all(grid._planar_distance_m(recent[0].lat, recent[0].lon, point.lat, point.lon)
                    <= STOP_CONFIRM_RADIUS_M for point in recent))


def calibrate_stop_bias(grid, fixes, assignments, anchors, *, max_age_seconds=60.0):
    """Causally estimate a short-lived GPS offset from an independent known stop.

    Returns corrected fixes and their indexes. No later fix or evaluation
    reference is used to estimate an earlier correction. This is opt-in because
    a stop's GNSS bias need not remain constant after the user leaves it.
    """
    if not math.isfinite(max_age_seconds) or max_age_seconds <= 0:
        raise ValueError("bias maximum age must be finite and positive")
    anchors = tuple(dict.fromkeys(anchors))
    if not anchors:
        raise ValueError("bias calibration requires independent stop anchors")
    for anchor in anchors:
        grid.lat_lon_to_cell_index(anchor.lat, anchor.lon)
    corrected, indexes = [], set()
    recent = deque()
    active_anchor = bias = last_calibration = previous = None
    for i, (fix, assignment) in enumerate(zip(fixes, assignments, strict=True)):
        teleport = previous is not None and grid._planar_distance_m(
            previous.lat, previous.lon, fix.lat, fix.lon,
        ) > 3 * grid.hex_height + grid.hysteresis_meters
        if assignment.after_gap or teleport:
            bias = last_calibration = active_anchor = None
            recent.clear()
        anchor = None
        if not assignment.moving:
            radius = min(8.0, max(2.0, 2 * fix.accuracy_m))
            matches = [p for p in anchors if grid._planar_distance_m(
                fix.lat, fix.lon, p.lat, p.lon,
            ) <= radius]
            if len(matches) == 1:
                anchor = matches[0]
        if anchor != active_anchor or assignment.elapsed_s > STOP_MAX_FIX_GAP_SECONDS:
            recent.clear()
            active_anchor = anchor
        if anchor is not None:
            recent.append(fix)
            if _quiet_window(grid, recent):
                bias = (median(p.lat for p in recent) - anchor.lat,
                        median(grid._wrap_longitude(p.lon - anchor.lon) for p in recent))
                last_calibration = fix.timestamp_s
        current = fix
        if bias is not None and fix.timestamp_s - last_calibration <= max_age_seconds:
            latitude = fix.lat - bias[0]
            if -90 <= latitude <= 90:
                current = replace(fix, lat=latitude, lon=grid._wrap_longitude(fix.lon - bias[1]))
                indexes.add(i)
        corrected.append(current)
        previous = fix
    return tuple(corrected), frozenset(indexes)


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
    calibrate_bias: bool = False,
) -> DwellReport:
    """Attribute each accepted interval to its starting fix's tracked cell."""
    dwell: dict[int, float] = defaultdict(float)
    uncertain: dict[int, float] = defaultdict(float)
    skipped = moving_seconds = anchored_seconds = 0.0
    transitions = uncertain_transitions = 0
    count = 0
    uncertain_stopped = bias_corrected_seconds = 0.0
    stop_recoveries = 0
    previous = None
    anchors = tuple(stop_anchors)
    if calibrate_bias and not anchors:
        raise ValueError("bias calibration requires independent stop anchors")
    if anchors:
        fixes = tuple(fixes)
        assigned = list(assign_fixes(grid, fixes, max_gap_seconds=max_gap_seconds))
        matched = confirmed_stop_anchors(grid, fixes, assigned, anchors)
        if calibrate_bias:
            corrected, indexes = calibrate_stop_bias(grid, fixes, assigned, anchors)
            assigned = [replace(f, bias_corrected=i in indexes) for i, f in enumerate(
                assign_fixes(grid, corrected, max_gap_seconds=max_gap_seconds),
            )]
        for index, anchor in matched.items():
            cell_index = grid.lat_lon_to_cell_index(anchor.lat, anchor.lon)
            assigned[index] = replace(assigned[index], cell_index=cell_index, anchored=True)
    else:
        assigned = assign_fixes(grid, fixes, max_gap_seconds=max_gap_seconds)
    for current in assigned:
        count += 1
        stop_recoveries += current.stop_recovered
        if current.after_gap:
            skipped += current.elapsed_s
        elif previous is not None:
            dwell[previous.cell_index] += current.elapsed_s
            if previous.moving:
                moving_seconds += current.elapsed_s
            if previous.anchored:
                anchored_seconds += current.elapsed_s
            if previous.bias_corrected:
                bias_corrected_seconds += current.elapsed_s
            if not previous.stable:
                uncertain[previous.cell_index] += current.elapsed_s
                if not previous.moving and not previous.anchored:
                    uncertain_stopped += current.elapsed_s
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
        uncertain_stopped_seconds=uncertain_stopped,
        bias_corrected_seconds=bias_corrected_seconds,
        stop_recoveries=stop_recoveries,
    )
