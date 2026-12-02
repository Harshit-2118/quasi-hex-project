# GPS dwell-time benchmark

The [same-tracker comparison](SAME_TRACKER_BENCHMARK.md) adds H3 fixed/adaptive tracking on these identical traces, three seeds, and the real GPS recordings. It also reports pointwise wrong-cell time and a common position-error metric. The original baselines below are retained for comparison.

For the comparison on phone GPS recordings with surveyed references, see the [real GPS benchmark](REAL_DWELL_BENCHMARK.md).

Run from the project root:

```bash
python -m pip install -r requirements-benchmark.txt
python -m tools.benchmark_dwell --seed 42
```

Use `--json` for precise scores and version metadata. H3 is an optional benchmark dependency. The dwell command works without it.

## Method

The default run uses 36 synthetic tracks with known positions near New York, London, and Bengaluru. Each track has 121 fixes spaced one second apart, covering 120 seconds. The cases are stationary, stop-and-go, and continuous walking. Reported accuracy ranges from 1.5 to 10 m. The generator adds temporally correlated Gaussian noise with the reported accuracy as an approximate 68% radius. Every method receives the same noisy coordinates in the same order. Reference cells are obtained by assigning the clean coordinates within each method's grid.

Quasi-Hex fixed uses a 2 m boundary buffer. The adaptive tracker starts with the same buffer and drops to 0.5 m during detected movement. Its motion detector compares positions smoothed over 1.5 s and 8 s time constants. Two consecutive fixes must put the smoothed positions at least `max(2.5 m, 0.85 × smoothed accuracy)` apart to enter moving mode. The buffer returns to 2 m when separation falls below `max(1.5 m, 0.60 × smoothed accuracy)`. Long gaps reset both the detector and the cell tracker.

The H3 direct methods use the official `latlng_to_cell` function. The H3 two-fix baseline changes cells after two consecutive assignments to the same new cell. H3 resolutions 12 and 13 bracket Quasi-Hex's nominal 75 m² interior slots. Their mean hexagon areas are about 307 m² and 44 m². [H3 coordinate indexing](https://uber.github.io/h3-py/api_quick.html#geographic-coordinates) · [H3 cell statistics](https://h3geo.org/docs/core-library/restable/)

- **Dwell error** is half the sum of absolute differences in dwell seconds across cells, divided by total track seconds. It gives the fraction of time that would need to move between cells to match the clean dwell totals. It measures the dwell distribution across cells.
- **False switches** are observed directed cell transitions without a matching clean transition within ±2 seconds. Each clean transition can match once.
- **Missed switches** are clean directed transitions without a match. Cleaner tracks have different transition counts across grid geometries and resolutions.

## Results with seed 42

Measured on Windows with Python 3.13.9, h3-py 4.5.1, and H3 core 4.5.0.

| Method | Dwell error, all tracks | False switches, all tracks | Missed / true switches | Dwell error, stationary | False switches, stationary |
|---|---:|---:|---:|---:|---:|
| Quasi-Hex direct | 40.09% | 1,916 | 155 / 306 | 50.21% | 676 |
| Quasi-Hex fixed | 44.28% | 540 | 246 / 306 | 47.08% | 153 |
| Quasi-Hex adaptive | 40.69% | 779 | 183 / 306 | 47.92% | 178 |
| H3 resolution 12 direct | 21.64% | 1,067 | 50 / 161 | 29.51% | 377 |
| H3 resolution 13 direct | 43.94% | 2,192 | 231 / 412 | 54.10% | 770 |
| H3 resolution 13, two-fix | 45.58% | 467 | 279 / 412 | 48.61% | 161 |

On the same seed-42 walking traces, the adaptive tracker missed **131 of 224** clean switches, compared with **178** for the fixed tracker. Walking dwell error fell from **39.79% to 31.81%**. During stationary traces, direct assignment made 676 false switches, fixed tracking made 153, and adaptive tracking made 178. Adaptive tracking retained a 74% reduction in stationary false switches relative to direct assignment.

H3 resolution 12 had the lowest overall dwell error at a coarser spatial scale. Adaptive Quasi-Hex had lower overall dwell error than both resolution-13 H3 baselines. Two-fix H3 made fewer false switches. Different grids have different numbers of clean transitions, so use the missed-switch denominators when comparing grids.

### Repeat runs

| Seed | Walking missed switches, fixed → adaptive | Walking dwell error, fixed → adaptive | Stationary false switches, direct / fixed / adaptive |
|---|---:|---:|---:|
| 42 | 178 → 131 | 39.79% → 31.81% | 676 / 153 / 178 |
| 2026 | 176 → 126 | 38.68% → 30.21% | 674 / 151 / 158 |
| 314159 | 181 → 138 | 41.74% → 29.93% | 716 / 190 / 205 |

Seeds 42 and 2026 reproduce the original traces. The movement thresholds were tightened after initial runs on those seeds to preserve more stationary filtering. Seed 314159 checked the final thresholds on another set of synthetic traces. Real GPS traces, grid size, and filter settings can change the ranking.
