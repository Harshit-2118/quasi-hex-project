# Stop bias and walking-transition improvements

Evaluated on December 2, 2026 and published with the tracker changes.
The Render demo remains on its separately deployed revision.

Validation passed all **115 tests** and Ruff, including causal-prefix checks,
gap/expiry/repositioning resets, CLI wiring and identical H3 corrections.

The default GPS-only tracker now conservatively recovers from an initial wrong
cell latch when precise, repeated stopped fixes support another cell. Its
measured Quasi-Hex scores on the existing real recordings and all three
synthetic seeds are unchanged, preserving the previous walking gains.

An **opt-in correction using an independently known stop** reduces real
walking misses from **21/37 to 19/37**, false switches from **19 to 18**, and
walking dwell error from **37.28% to 36.69%**, compared with the previous
anchor-only run. Mean center error improves from **6.30 m to 6.10 m**. Stop
dwell error remains **0%** with the shared anchor correction. Without an
independent anchor, persistent systematic bias remains unresolved: the
GPS-only stop dwell error is still **25%** on these recordings.

## Changes

### Conservative recovery from a wrong-cell latch

After at least three non-moving fixes spanning six seconds, all fixes must
be within 2 m of the first, lie in the same candidate cell, and have reported
accuracy radii that fit inside that cell. Only then can the tracker release
an earlier cell held by hysteresis. Moving fixes, gaps over three seconds,
cell disagreement, or inadequate accuracy prevent this correction. The
existing stability/confidence rule remains conservative after a recovery.
`stop_recoveries` counts actual recoveries.

This fixes the regression case of one initial outlier followed by precise
fixes in the correct neighboring cell. It does not establish which cell is
correct when an entire stopped cluster is biased or its accuracy overlaps
a boundary. `uncertain_stopped_seconds` reports stopped time that fails the
existing stability rule and is not matched to a known stop. This is a
heuristic uncertainty indicator, not a detector for every possible GPS bias.

### Optional calibration from a known stop

`--calibrate-stop-bias` requires `--stop-anchors`. A unique nearby independently
known coordinate, raw GPS movement flags, and the same six-second / 2 m
repeatability check are used to estimate a median latitude/longitude offset.
The offset is subtracted from subsequent GPS fixes for at most **60 seconds**
after the latest calibration. Gaps over 30 seconds or repositioning over the
existing physical teleport threshold discard it. A new consistent stop can
refresh the estimate. Reported GPS accuracy is never reduced.

The offset estimate uses only the prefix available at each fix. Regression
tests verify that adding later fixes cannot change earlier corrections. The
known-stop dwell matcher separately retains its existing retrospective
confirmation, so the complete anchored dwell report remains offline analysis.
`bias_corrected_seconds` records accepted intervals using corrected fixes.

GNSS bias can change after leaving a stop. This correction is explicitly
opt-in and expires; these small exploratory gains do not establish that
60 seconds is optimal or that correction helps on other routes. An
independent anchor must not be replaced with evaluation ground truth.

## Same-policy comparison on the original real traces

All runs use the same phone/reference files, timestamps and scored spans:
1,107 fixes, 116 stop seconds and 169 walking seconds. Each grid still has
its own reference cells. H3 r12 and r13 receive the same movement policy,
conservative stop recovery and, in the calibrated run, the **same corrected
GPS coordinates** as Quasi-Hex. The anchor mask is computed once from the raw
trace and supplied unchanged to every comparator. RTK evaluation positions
are never passed into the tracker or calibration.

### GPS-only, revised default

| Method | Stop dwell error | Walking dwell error | Walking wrong-cell time | Walking missed / true | Walking false switches | Walking mean center error |
|---|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive | 25.00% | 39.05% | 50.30% | 21 / 37 | 20 | 6.45 m |
| H3 r13 adaptive | 59.48% | 55.03% | 62.13% | 39 / 49 | 35 | 5.68 m |
| H3 r12 adaptive | 0.00% | 20.71% | 26.04% | 10 / 22 | 10 | 7.69 m |

### Independent anchor, without walking-bias calibration

| Method | Stop dwell error | Walking dwell error | Walking wrong-cell time | Walking missed / true | Walking false switches | Walking mean center error |
|---|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive | 0.00% | 37.28% | 48.52% | 21 / 37 | 19 | 6.30 m |
| H3 r13 adaptive | 18.10% | 55.03% | 62.13% | 39 / 49 | 36 | 5.69 m |
| H3 r12 adaptive | 0.00% | 20.71% | 26.04% | 10 / 22 | 10 | 7.69 m |

### Independent anchor plus opt-in bias calibration

| Method | Stop dwell error | Walking dwell error | Walking wrong-cell time | Walking missed / true | Walking false switches | Walking mean center error |
|---|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive | 0.00% | 36.69% | 43.20% | 19 / 37 | 18 | 6.10 m |
| H3 r13 adaptive | 18.10% | 50.89% | 56.21% | 35 / 49 | 30 | 5.54 m |
| H3 r12 adaptive | 0.00% | 18.93% | 23.08% | 9 / 22 | 9 | 7.62 m |

Both grids benefit from the additional known-stop information. Quasi-Hex
keeps lower native-cell walking dwell error than H3 r13. H3 r13 keeps lower
mean geographic error to its assigned centers. H3 r12 keeps the lowest
native-cell dwell error at a coarser resolution. This is not an overall
superiority result.

## How tracking with H3 r13 improved

These changes improve GPS preprocessing and tracking around the official H3
indexer. Every result below uses the same recordings and scored spans.

| H3 r13 method | Stop dwell error | Walking dwell error | Walking missed / true | Walking false switches |
|---|---:|---:|---:|---:|
| Direct GPS indexing | 80.17% | 51.48% | 36 / 49 | 45 |
| Two-fix confirmation | 81.03% | 52.07% | 34 / 49 | 31 |
| Shared adaptive tracker, GPS-only | 59.48% | 55.03% | 39 / 49 | 35 |
| Adaptive plus independent stop anchor | 18.10% | 55.03% | 39 / 49 | 36 |
| Adaptive plus anchor and short-lived bias calibration | 18.10% | 50.89% | 35 / 49 | 30 |

Adaptive hysteresis reduced stop-cell error and some false switches relative
to direct indexing, but worsened walking dwell accuracy. The independent
stop anchor corrected confirmed stopped assignments. Short-lived bias
calibration then carried the offset into subsequent fixes, helping walking
assignments too.

Relative to anchor-only adaptive H3 r13, calibration reduced walking dwell
error by **4.14 percentage points** (55.03% to 50.89%, about **7.5% relative**),
missed transitions from **39 to 35**, false transitions from **36 to 30**,
and mean center error from **5.69 m to 5.54 m**. Stop-cell error remained
18.10%. Calibration beats direct GPS indexing's walking dwell error by
0.59 percentage points, but uses an independent anchor that direct indexing
does not receive.

Applying adaptive tracking alone did not improve every H3 metric. These
results cover two phones on one route, with extra information in the
anchored/calibrated cases. Quasi-Hex received the same correction, and RTK
evaluation positions were reserved for scoring. Full rows are in the raw
JSON reports.

### Per-phone walking results, anchor-only → calibrated

| Phone | Method | Dwell error | Missed / true | False switches | Mean center error |
|---|---|---:|---:|---:|---:|
| Samsung A52 | Quasi-Hex adaptive | 20.21% → 20.21% | 10 → 10 / 22 | 6 → 6 | 4.23 → 3.92 m |
| Samsung A52 | H3 r13 adaptive | 39.36% → 38.30% | 21 → 19 / 27 | 15 → 13 | 3.48 → 3.31 m |
| Samsung A52 | H3 r12 adaptive | 13.83% → 11.70% | 4 → 3 / 12 | 3 → 2 | 6.51 → 6.40 m |
| OnePlus Nord 2 | Quasi-Hex adaptive | 58.67% → 57.33% | 11 → 9 / 15 | 13 → 12 | 8.91 → 8.83 m |
| OnePlus Nord 2 | H3 r13 adaptive | 74.67% → 66.67% | 18 → 16 / 22 | 21 → 17 | 8.46 → 8.34 m |
| OnePlus Nord 2 | H3 r12 adaptive | 29.33% → 28.00% | 6 → 6 / 10 | 7 → 7 | 9.17 → 9.15 m |

The Quasi-Hex miss reduction comes from OnePlus (11 → 9); Samsung remains
10/22. Samsung's native-cell walking dwell error is unchanged at 20.21%,
while OnePlus improves from 58.67% to 57.33%. These modest effects matter
for interpreting the aggregate result.

## Why coarser r12 scores so well

H3 r12 has a global mean hexagon area of about **307 m²**, compared with
**44 m²** at r13 and nominal **75 m²** for this Quasi-Hex grid. Near the first
scored stop, the actual H3 areas are about **232 m²** and **33 m²**. Thus the
r12 cell there has roughly **3.1 times** the Quasi-Hex slot area. A several-metre
GPS error can remain inside the same coarse cell, and walking crosses fewer
boundaries: 22 reference transitions for r12 versus 37 for Quasi-Hex and 49
for r13 on these spans. [Official H3 area tables](https://h3geo.org/docs/core-library/restable/)

The dwell score compares each grid with its own cells, so larger bins make
that task easier without necessarily locating the walker more accurately.
In the calibrated run, r12's mean walking center error is **7.62 m**, versus
**6.10 m** for Quasi-Hex and **5.54 m** for r13. Zero stop-cell error still
does not mean zero position error. Boundary placement, not just area, also
affects these specific stops.

## Approaches rejected during this iteration

- A causal constant-velocity position filter reduced some jitter but worsened
  walking dwell scores and a stop assignment.
- Removing the movement buffer unconditionally increased false switches.
- A heading-based early release still regressed a phone's walking results.
- A one-fix lookahead median filter reduced synthetic jitter but did not
  improve aggregate real walking misses and regressed a synthetic seed.

These were exploratory trials on already-used evaluation traces, not held-out
validation. None replaces the walking policy. The accepted GPS-only change
preserves all Quasi-Hex baseline metrics across the existing traces; the
anchor-based gain is reported as a separate, extra-information scenario.

## Reproduce and remaining work

```bash
python -m pip install -r requirements-benchmark.txt
python -m tools.benchmark_dwell --seed 42 --json
python -m tools.benchmark_dwell --seed 2026 --json
python -m tools.benchmark_dwell --seed 314159 --json
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus --anchor-reference path/to/NMND17420010S_2023-08-01_11-57-51.pos
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus --anchor-reference path/to/NMND17420010S_2023-08-01_11-57-51.pos --calibrate-stop-bias
python quasi_hex_cli.py dwell track.csv --stop-anchors independent-stops.csv --calibrate-stop-bias --json
```

Source dataset attribution and span selection remain in the
[real benchmark notes](REAL_DWELL_BENCHMARK.md). The original same-policy
comparison is retained in [SAME_TRACKER_BENCHMARK.md](SAME_TRACKER_BENCHMARK.md).
New raw reports and source/input fingerprints are in
[`benchmark-results/tracker-v2`](benchmark-results/tracker-v2/manifest.json).
`adaptive v1` rows and `assign_fixes(..., refine_stops=False)` retain the
previous policy for regression comparisons. Calibrated report v1 rows use
the calibrated input too; compare separate report files to measure the
effect of the extra input information.

Next priorities are held-out routes and devices, bias drift/expiry testing,
matched-area and geographic-region scoring, transition-delay measurement,
and better uncertainty calibration. GPS-only systematic bias remains an
open limitation, not a solved problem. The live demo has not been changed.
