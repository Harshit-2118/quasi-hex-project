"""Replay two Tampere S2 smartphone tracks against their RTK references."""

import json
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from itertools import groupby
from math import cos, hypot, isfinite, radians
from pathlib import Path
from statistics import median

from quasi_hex_dwell import (
    DEFAULT_MAX_GAP_SECONDS,
    GPSFix,
    StopAnchor,
    assign_fixes,
    calibrate_stop_bias,
    confirmed_stop_anchors,
)
from quasi_hex_grid import QuasiHexGrid
from tools.benchmark_dwell import Score, confirmed_track
from tools.h3_tracking import H3TrackingGrid

PAIRS = {
    'Samsung A52': ('log_SamsungA52_20230811101903.txt', 'NMND17420010S_2023-08-11_07-29-33.pos'),
    'OnePlus Nord 2': ('log_OnePlusNord2_20230811103018.txt', 'NMND17420010S_2023-08-11_07-40-20.pos'),
}


def distance(first, second):
    lat, lon = first
    return 111320 * hypot(second[0] - lat, cos(radians(lat)) * (second[1] - lon))


def android_fixes(file):
    fixes = {}
    with file.open(encoding='utf-8-sig', errors='replace') as stream:
        for line in stream:
            if not line.startswith('Fix,gps,'):
                continue
            parts = line.split(',')
            lat, lon, accuracy = map(float, (parts[2], parts[3], parts[6]))
            timestamp = int(parts[8]) / 1000
            second = round(timestamp)
            offset = abs(timestamp - second)
            if not (isfinite(accuracy) and accuracy >= 0 and -90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            if offset <= 0.5 and (second not in fixes or offset < fixes[second][1]):
                fixes[second] = ((lat, lon, accuracy), offset)
    return {time: values[0] for time, values in sorted(fixes.items())}


def rtk_positions(file):
    reference = {}
    with file.open(encoding='ascii', errors='replace') as stream:
        for line in stream:
            if not line.strip() or line.startswith('%'):
                continue
            d, t, lat, lon, _, quality, *_ = line.split()
            # The 2023 S2 references use GPS time, 18 seconds ahead of UTC.
            dt = datetime.fromisoformat(d.replace('/', '-') + 'T' + t).replace(tzinfo=timezone.utc)
            second = round(dt.timestamp() - 18)
            reference[second] = ((float(lat), float(lon)), int(quality))
    return reference


def consecutive(seconds):
    for _, group in groupby(enumerate(seconds), key=lambda item: item[1] - item[0]):
        yield [second for _, second in group]


def phase_segments(android, reference):
    """Select documented stop windows and reference-confirmed walking spans."""
    start, end = min(android), max(android)
    fixed = {t: coords for t, (coords, q) in reference.items() if q == 1}
    for lo, hi in ((start, start + 29), (end - 29, end)):
        for segment in consecutive(t for t in range(lo, hi + 1) if t in fixed and t in android):
            if len(segment) < 10:
                continue
            point = tuple(median(fixed[t][i] for t in segment) for i in (0, 1))
            if max(distance(point, fixed[t]) for t in segment) <= 1.0:
                yield 'stop', segment, [point] * len(segment)
    walking = []
    for t in range(start + 30, end - 29):
        if t in android and all(second in fixed for second in range(t - 2, t + 3)):
            speed = distance(fixed[t - 2], fixed[t + 2]) / 4
            if 0.5 <= speed <= 3.0:
                walking.append(t)
    for segment in consecutive(walking):
        if len(segment) >= 5:
            yield 'walk', segment, [fixed[t] for t in segment]


def evaluate(grid, h3, android, reference, anchors=(), anchor_mask=None):
    fixes = [GPSFix(t, *position) for t, position in android.items()]
    adaptive = list(assign_fixes(grid, fixes))
    methods = {
        'Quasi-Hex direct': (grid.lat_lon_to_cell_index,
                            [grid.lat_lon_to_cell_index(f.lat, f.lon) for f in fixes]),
        'Quasi-Hex fixed': (grid.lat_lon_to_cell_index,
                           [f.cell_index for f in assign_fixes(grid, fixes, adaptive=False)]),
        'Quasi-Hex adaptive': (grid.lat_lon_to_cell_index, [f.cell_index for f in adaptive]),
        'Quasi-Hex adaptive v1': (grid.lat_lon_to_cell_index, [
            f.cell_index for f in assign_fixes(grid, fixes, refine_stops=False)
        ]),
    }
    centers = dict.fromkeys(methods, grid.cell_index_to_lat_lon)
    for res in (12, 13):
        adapter = H3TrackingGrid(grid, res)
        h3_cell = adapter.lat_lon_to_cell_index
        direct = [h3_cell(f.lat, f.lon) for f in fixes]
        methods[f'H3 r{res} direct'] = h3_cell, direct
        for use_adaptive, label in ((False, 'fixed'), (True, 'adaptive')):
            methods[f'H3 r{res} {label}'] = h3_cell, [
                f.cell_index for f in assign_fixes(adapter, fixes, adaptive=use_adaptive)
            ]
        methods[f'H3 r{res} adaptive v1'] = h3_cell, [
            f.cell_index for f in assign_fixes(adapter, fixes, refine_stops=False)
        ]
        if res == 13:
            filtered = []
            start = 0
            for i, (before, after) in enumerate(zip(fixes, fixes[1:], strict=False), start=1):
                if after.timestamp_s - before.timestamp_s > DEFAULT_MAX_GAP_SECONDS:
                    filtered.extend(confirmed_track(direct[start:i]))
                    start = i
            filtered.extend(confirmed_track(direct[start:]))
            methods['H3 r13 two-fix'] = h3_cell, filtered
        for name in methods:
            if name.startswith(f'H3 r{res} '):
                centers[name] = adapter.cell_index_to_lat_lon

    matched = (anchor_mask if anchor_mask is not None else
               confirmed_stop_anchors(grid, fixes, adaptive, anchors) if anchors else {})
    if anchors:
        # Give every tracker the same anchor information and confirmed-stop mask.
        for name, (assign, observed) in tuple(methods.items()):
            if name == 'Quasi-Hex direct':
                continue
            updated = observed.copy()
            for i, anchor in matched.items():
                updated[i] = assign(anchor.lat, anchor.lon)
            methods[f'{name}, anchored'] = assign, updated
            centers[f'{name}, anchored'] = centers[name]

    scores = {phase: {name: Score() for name in methods} for phase in ('stop', 'walk')}
    indexes = {int(fix.timestamp_s): i for i, fix in enumerate(fixes)}
    count = Counter()
    for phase, seconds, clean in phase_segments(android, reference):
        count[phase] += 1
        for name, (assign, observed) in methods.items():
            truth = [assign(*point) for point in clean]
            scores[phase][name].add(truth, [observed[indexes[t]] for t in seconds],
                                    clean, centers[name])
    return dict(count), scores


def dataset_file(root, folder, filename):
    nested = root / folder / filename
    return nested if nested.is_file() else root / filename


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Extracted S2_dynamic_campus directory')
    parser.add_argument('--anchor-reference', type=Path,
                        help='Separate S1 stationary RTK .pos file for an anchored comparison')
    parser.add_argument('--calibrate-stop-bias', action='store_true',
                        help='Use a causal, 60-second GPS offset from the independent S1 stop')
    args = parser.parse_args()
    if args.calibrate_stop_bias and args.anchor_reference is None:
        parser.error('--calibrate-stop-bias requires --anchor-reference')
    try:
        import h3
    except ModuleNotFoundError as exc:
        if exc.name != 'h3':
            raise
        parser.exit(1, 'Install the benchmark extras with pip install -r requirements-benchmark.txt\n')

    config = Path(__file__).resolve().parents[1] / 'config.yaml'
    grid = QuasiHexGrid.from_config(str(config), verbose=False)
    report = {'h3_versions': h3.versions(), 'devices': {}, 'input_sha256': {},
              'processing': {'stop_bias_calibration': args.calibrate_stop_bias,
                             'bias_max_age_seconds': 60.0 if args.calibrate_stop_bias else None},
              'tracker': {'stopped_buffer_m': grid.hysteresis_meters,
                          'policy': 'quiet-stop-recovery-v2',
                          'moving_buffer_m': grid.hysteresis_meters * 0.25,
                          'teleport_base_m': 3 * grid.hex_height}}
    anchors = ()
    if args.anchor_reference is not None:
        if not args.anchor_reference.is_file():
            parser.error('The independent S1 anchor reference file was not found')
        report['input_sha256'][args.anchor_reference.name] = sha256(args.anchor_reference.read_bytes()).hexdigest()
        points = [point for point, quality in rtk_positions(args.anchor_reference).values() if quality == 1]
        if not points:
            parser.error('No ambiguity-fixed positions in the independent anchor reference')
        anchors = (StopAnchor(*(median(point[i] for point in points) for i in (0, 1))),)
    aggregate = {'stop': {}, 'walk': {}}
    for name, (phone, rtk) in PAIRS.items():
        phone_file = dataset_file(args.root, 'raw', phone)
        rtk_file = dataset_file(args.root, '_reference/rover', rtk)
        for file in (phone_file, rtk_file):
            if not file.is_file():
                parser.error(f'Missing Tampere S2 file: {file.name}')
            report['input_sha256'][file.name] = sha256(file.read_bytes()).hexdigest()
        if args.anchor_reference is not None and args.anchor_reference.samefile(rtk_file):
            parser.error('The stop anchor must come from an independent S1 recording')
        android, reference = android_fixes(phone_file), rtk_positions(rtk_file)
        if not android or not reference:
            parser.error(f'{name}: no usable GPS fixes or reference rows')
        mask, corrected_indexes = None, ()
        if args.calibrate_stop_bias:
            raw = [GPSFix(t, *position) for t, position in android.items()]
            raw_assigned = list(assign_fixes(grid, raw))
            mask = confirmed_stop_anchors(grid, raw, raw_assigned, anchors)
            corrected, corrected_indexes = calibrate_stop_bias(grid, raw, raw_assigned, anchors)
            android = {f.timestamp_s: (f.lat, f.lon, f.accuracy_m) for f in corrected}
        count, scores = evaluate(grid, h3, android, reference, anchors, mask)
        report['devices'][name] = {
            'phone_fixes': len(android), 'segments': count,
            'bias_corrected_fixes': len(corrected_indexes),
            'scores': {phase: {method: score.to_dict() for method, score in methods.items()
                               if score.seconds} for phase, methods in scores.items()},
        }
        for phase, methods in scores.items():
            for method, score in methods.items():
                total = aggregate[phase].setdefault(method, Score())
                for field, value in vars(score).items():
                    setattr(total, field, getattr(total, field) + value)
    report['aggregate'] = {phase: {method: score.to_dict() for method, score in methods.items()
                                   if score.seconds} for phase, methods in aggregate.items()}
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
