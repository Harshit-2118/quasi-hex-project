# The same adaptive tracker on Quasi-Hex and H3

For the subsequent conservative stop recovery and optional independent-stop bias calibration, see [tracker improvements and the repeated H3 comparison](TRACKER_IMPROVEMENTS.md). This report retains the previous policy's results as a baseline.

Measured on December 2, 2026, using Python 3.13.9, h3-py 4.5.1 and H3 core 4.5.0.

**Quasi-Hex wins walking cell-dwell accuracy against H3 r13 on these traces,
but H3 r13 wins mean position-to-assigned-center error. Coarser H3 r12 wins
cell-dwell accuracy. These are different tradeoffs, not an overall ranking.**

## What is held equal

The benchmark-only `H3TrackingGrid` adapter supplies H3 cell indexes, centers
and polygon edges to the existing tracker. It inherits the original
`QuasiHexGrid.encode_with_hysteresis` function. Both grids run the same
`assign_fixes`, `TrackingEncoder`, and `_MotionDetector` code. No H3-specific
movement threshold was fitted and no production tracker logic was changed.

- Identical noisy input fixes, timestamps, reported accuracy and ordering.
- Identical motion detector with 1.5 s / 8 s smoothing, two-fix movement
  confirmation, and existing accuracy-dependent entry/exit thresholds.
- Identical 2 m stopped buffer and 0.5 m moving buffer.
- Identical physical teleport gate: `3 × 8.660254... m + active buffer`.
  The gate deliberately uses the same metre value for both H3 resolutions,
  rather than scaling with their different cell dimensions.
- Identical reset after gaps over 30 seconds, one-second scoring spans,
  left-hold dwell accounting, and ±2-second directed-transition matching.
- H3 depth is minimum point-to-segment distance over the full boundary returned
  by `cell_to_boundary`. It uses the same local metres-per-degree scales as
  Quasi-Hex. Longitude deltas wrap across the antimeridian. This is a local
  planar approximation for these small cells, not a global geodesic distance
  algorithm validated at the poles.
- The optional anchored run gives every comparator the same independent S1
  stop coordinate and the same confirmed-stop mask. That mask depends on GPS
  movement and repeatability, not on H3 or Quasi-Hex cell membership. It uses
  retrospective confirmation, so anchored results are offline dwell analysis.

## Inputs and metrics

The real recordings, reference filtering, stop windows and walking spans are
unchanged from [the original real benchmark](REAL_DWELL_BENCHMARK.md).
There are 1,107 phone fixes across two devices on one route, with 116 scored
stop seconds and 169 scored walking seconds. RTK positions/activity labels
are used for scoring only. The additional anchor comes from a separate S1
survey, never from the S2 evaluation reference.

Synthetic seeds 42, 2026 and 314159 each replay the original 36 traces across
three locations, three activity scenarios and four reported accuracies. No
trace generator, movement threshold or scoring window was changed. Both the
old synthetic seed-42 and GPS-only real baseline metrics reproduced exactly.

The JSON reports include SHA-256 fingerprints of the real source files or
the generated clean/noisy synthetic sequences, versions, tracker constants,
per-device results and all direct/fixed/adaptive/two-fix baselines.

- **Cell-dwell error** is half the sum of absolute errors in per-cell dwell
  totals, divided by scored seconds. It can hide time spent in the wrong cell
  if later assignments make the totals balance.
- **Wrong-cell time** compares each estimated assignment with the reference
  assignment at the same instant. It prevents that cancellation.
- **Mean center error** measures metres from each RTK/clean position to the
  estimated cell's center, using the same local distance metric for all grids.
  This includes cell quantization as well as tracking error. It is not the
  phone's raw GPS error and the tracker does not output a continuous position.
- **False/missed switches** match the same directed cell pair within ±2 s.
  Clean transition counts differ by grid, so retain the denominators.

Cell sizes are **not matched**: Quasi-Hex has nominal 75 m² slots. Global H3
mean hexagon areas are about 307 m² at r12 and 44 m² at r13. At the first
scored Samsung stop (`61.4492238225, 23.856274612`), actual H3 areas are
232.16 m² and 33.17 m². Boundary orientation and placement also differ.
Lower native-cell dwell error therefore does not establish better absolute
positioning. [Official H3 cell statistics](https://h3geo.org/docs/core-library/restable/)
and [H3 geometry API](https://uber.github.io/h3-py/api_quick.html#geographic-coordinates).

## Real GPS-only results

| Method | Stop dwell error | Stop false switches | Walking dwell error | Walking wrong-cell time | Walking mean center error | Walking missed / true switches | Walking false switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive | 25.00% | 1 | 39.05% | 50.30% | 6.45 m | 21 / 37 | 20 |
| H3 r12 adaptive | 0.00% | 0 | 20.71% | 26.04% | 7.69 m | 10 / 22 | 10 |
| H3 r13 adaptive | 59.48% | 1 | 55.03% | 62.13% | 5.68 m | 39 / 49 | 35 |

Quasi-Hex reduces walking dwell error by **15.98 percentage points** versus
H3 r13 (39.05% versus 55.03%), with fewer false walking switches (20 versus 35)
and a lower missed-transition fraction (21/37 versus 39/49). H3 r13 has lower
walking center error (5.68 m versus 6.45 m) and lower stop center error
(3.49 m versus 4.01 m). Equal stop false-switch counts do not imply equal
stop accuracy: both make one false switch, but wrong-stop time is 25.00%
for Quasi-Hex and 59.48% for H3 r13.

H3 r12 has the lowest walking cell-dwell error and zero wrong-stop time on
this sample. Its walking center error is worse than Quasi-Hex's (7.69 m
versus 6.45 m), consistent with a spatial-resolution tradeoff. Zero wrong-cell
time is not zero geographic error; r12 stop center error is still 3.09 m.

### Per phone

#### Samsung A52

| Method | Stop dwell error | Stop false switches | Walking dwell error | Walking wrong-cell time | Walking mean center error | Walking missed / true switches | Walking false switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive | 50.00% | 1 | 23.40% | 37.23% | 4.49 m | 10 / 22 | 7 |
| H3 r12 adaptive | 0.00% | 0 | 13.83% | 17.02% | 6.51 m | 4 / 12 | 3 |
| H3 r13 adaptive | 18.97% | 1 | 39.36% | 48.94% | 3.48 m | 21 / 27 | 15 |

#### OnePlus Nord 2

| Method | Stop dwell error | Stop false switches | Walking dwell error | Walking wrong-cell time | Walking mean center error | Walking missed / true switches | Walking false switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive | 0.00% | 0 | 58.67% | 66.67% | 8.91 m | 11 / 15 | 13 |
| H3 r12 adaptive | 0.00% | 0 | 29.33% | 37.33% | 9.17 m | 6 / 10 | 7 |
| H3 r13 adaptive | 100.00% | 0 | 74.67% | 78.67% | 8.44 m | 18 / 22 | 20 |

Quasi-Hex beats H3 r13 on walking cell-dwell error for each phone, not just
the aggregate. H3 r13 beats Quasi-Hex on mean walking center error for each
phone. At stops, H3 r13 beats Quasi-Hex on Samsung cell-dwell error but loses
on OnePlus. OnePlus H3 r13 can stay completely steady in the wrong cell:
zero false stop switches and 100% wrong-stop time. Quasi-Hex shows the same
failure class at the biased first Samsung stop. Filtering jitter alone cannot
identify the correct side of a boundary when all fixes are biased.

## Same independent stop anchor

| Method | Stop dwell error | Stop false switches | Walking dwell error | Walking wrong-cell time | Walking mean center error | Walking missed / true switches | Walking false switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quasi-Hex adaptive, anchored | 0.00% | 0 | 37.28% | 48.52% | 6.30 m | 21 / 37 | 19 |
| H3 r12 adaptive, anchored | 0.00% | 0 | 20.71% | 26.04% | 7.69 m | 10 / 22 | 10 |
| H3 r13 adaptive, anchored | 18.10% | 2 | 55.03% | 62.13% | 5.69 m | 39 / 49 | 36 |

Quasi-Hex reaches zero wrong-stop time and preserves its 21/37 walking
misses. H3 r13 still has 18.10% stop error. A known coordinate does not force
all grids to agree with a separate reference recording: small coordinate
differences near differently placed boundaries can remain important. The
shared stop matcher also leaves unconfirmed fixes untouched. H3 r12 already
has zero stop-cell error without the anchor. This anchored result is not a
GPS-only improvement and is not evidence that the anchor is useless for H3.

## Synthetic walking results with the same adaptive policy

| Seed | Method | Dwell error | Wrong-cell time | Mean center error | Missed / true switches | False switches |
|---|---|---:|---:|---:|---:|---:|
| 42 | Quasi-Hex adaptive | 31.81% | 45.28% | 5.48 m | 131 / 224 | 340 |
| 42 | H3 r12 adaptive | 15.42% | 26.60% | 8.04 m | 40 / 111 | 195 |
| 42 | H3 r13 adaptive | 38.82% | 52.57% | 5.04 m | 181 / 295 | 365 |
| 2026 | Quasi-Hex adaptive | 30.21% | 48.54% | 5.66 m | 126 / 229 | 318 |
| 2026 | H3 r12 adaptive | 15.21% | 28.12% | 8.18 m | 37 / 112 | 226 |
| 2026 | H3 r13 adaptive | 41.25% | 55.35% | 5.29 m | 178 / 281 | 371 |
| 314159 | Quasi-Hex adaptive | 29.93% | 45.69% | 5.40 m | 138 / 231 | 329 |
| 314159 | H3 r12 adaptive | 15.42% | 25.42% | 7.95 m | 50 / 113 | 213 |
| 314159 | H3 r13 adaptive | 40.14% | 54.93% | 5.11 m | 192 / 289 | 367 |

Quasi-Hex has lower walking dwell error, wrong-cell fraction and false-switch
counts than H3 r13 on all three seeds. H3 r13 has lower mean walking center
error on all three. H3 r12 has lower native-cell walking dwell error on all
three but higher mean walking center error. Stationary ranking varies by seed:
Quasi-Hex has lower stationary dwell error than H3 r13 only on seed 314159;
H3 r13 has fewer stationary false switches on every seed. See JSON for the
stationary, stop-and-go and full-track results.

## All real GPS-only baselines

| Method | Stop dwell error | Stop false switches | Walking dwell error | Walking wrong-cell time | Walking mean center error | Walking missed / true switches | Walking false switches |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quasi-Hex direct | 25.00% | 1 | 36.69% | 46.75% | 6.27 m | 21 / 37 | 27 |
| Quasi-Hex fixed | 25.00% | 1 | 61.54% | 64.50% | 8.79 m | 32 / 37 | 16 |
| Quasi-Hex adaptive | 25.00% | 1 | 39.05% | 50.30% | 6.45 m | 21 / 37 | 20 |
| H3 r12 direct | 1.72% | 2 | 22.49% | 27.81% | 7.81 m | 12 / 22 | 13 |
| H3 r12 fixed | 0.00% | 0 | 29.59% | 36.09% | 9.03 m | 13 / 22 | 9 |
| H3 r12 adaptive | 0.00% | 0 | 20.71% | 26.04% | 7.69 m | 10 / 22 | 10 |
| H3 r13 direct | 80.17% | 8 | 51.48% | 66.27% | 5.62 m | 36 / 49 | 45 |
| H3 r13 fixed | 84.48% | 1 | 75.15% | 78.70% | 9.47 m | 47 / 49 | 17 |
| H3 r13 adaptive | 59.48% | 1 | 55.03% | 62.13% | 5.68 m | 39 / 49 | 35 |
| H3 r13 two-fix | 81.03% | 6 | 52.07% | 63.31% | 5.89 m | 34 / 49 | 31 |

Giving H3 the adaptive policy does not automatically improve every metric.
At r13, walking dwell error rises from 51.48% direct to 55.03% adaptive,
while false walking switches fall from 45 to 35. At r12, walking dwell error
falls from 22.49% direct to 20.71% adaptive. The identical physical buffer has
different effects on grids of different sizes. The earlier two-fix H3 result
is retained in the JSON and table rather than replaced silently.

## What should improve next

1. **Stop bias correction without anchoring to evaluation truth.** Quasi-Hex
   still has 25% wrong-stop time GPS-only. Test uncertainty-aware candidate
   cells, independent landmarks or additional sensor information. A stable
   wrong cell must count as a failure.
2. **Walking responsiveness.** Quasi-Hex still misses 21/37 reference
   transitions and makes 20 false switches. Measure detection latency as well
   as counts before adjusting thresholds.
3. **Resolution and tuning controls.** Compare matched physical cell areas
   and equal geographic stop regions. Tune buffer/detector parameters for each
   grid on separate training traces, then evaluate held-out routes. This run
   intentionally tests the same deployed policy, not each grid's optimum.
4. **Broader independent evaluation.** Two phones on one route and three
   previously used synthetic seeds do not establish general superiority.
   Add new routes, devices, boundary orientations, dropout rates and reliable
   ground truth before claiming generalization or statistical significance.
5. **Calibrated uncertainty and performance.** Test whether reported confidence
   predicts actual errors. Measure latency, throughput and memory separately;
   this benchmark makes no speed or resource-efficiency claim.

The defensible current claim is: **On the evaluated traces, Quasi-Hex with the
same adaptive policy had lower walking native-cell dwell error than H3 r13,
while H3 r13 had lower mean geographic error to assigned cell centers.**

## Reproduce

```bash
python -m pip install -r requirements-benchmark.txt
python -m tools.benchmark_dwell --seed 42 --json
python -m tools.benchmark_dwell --seed 2026 --json
python -m tools.benchmark_dwell --seed 314159 --json
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus --anchor-reference path/to/NMND17420010S_2023-08-01_11-57-51.pos
```

See [the original dataset attribution and exact filenames](REAL_DWELL_BENCHMARK.md#data-and-method).
Data are not bundled here; derived reports and fingerprints are in
[`benchmark-results/same-tracker`](benchmark-results/same-tracker/manifest.json).
The optional H3 regression tests are skipped when H3 is absent. A dedicated
GitHub CI job installs the benchmark extras, runs H3 geometry/tracker tests,
and replays synthetic seed 42 when these changes are pushed. The live demo's
runtime dependencies and Quasi-Hex v1 addresses are unchanged.
