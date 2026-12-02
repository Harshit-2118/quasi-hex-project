# GPS dwell-time benchmark on real tracks

The [same-tracker comparison](SAME_TRACKER_BENCHMARK.md) now runs the exact adaptive policy on H3 as well. It is the current comparison for judging grid differences. The direct and two-fix baseline results below remain reproducible.

The adaptive tracker missed **21 of 37** reference walking transitions, down from **32 of 37** with fixed tracking. Both trackers made **one** false cell switch across four verified stops. This tests two smartphone recordings of one urban route.

## Data and method

The recordings are from scenario S2 of Tampere University's Android GNSS dataset. The authors describe a pedestrian route with a 30-second stop at each end. The Samsung A52 and OnePlus Nord 2 logs are paired with separate backpack differential GNSS reference recordings, as identified in the authors' S2 analysis notebook. These two Android phone logs were selected because they were the smallest paired smartphone downloads for S2. The benchmark uses the phones' GPS-provider positions and reported horizontal accuracy. [Dataset and license](https://zenodo.org/records/8340005) · [Paper, sections 3 and 4.1.2](https://doi.org/10.3390/electronics12234781) · [Authors' S2 notebook](https://github.com/agrenier-gnss/MimirAnalyzer/blob/main/2023_Dataset_Hervanta/S2_campus.ipynb)

- Paired phone UTC and reference GPS timestamps on a one-second grid after applying the 18-second GPS-to-UTC offset. If multiple phone fixes fell in the same second, used the closest one. Every method received the same sequence of 1,107 valid phone fixes across the two recordings.
- Used only ambiguity-fixed reference positions (`Q=1`) for scoring. Verified each stop in the first or last 30 phone seconds by checking that the reference stayed within 1 m of its median position. Used that median as a constant reference for the stop.
- Scored walking spans of at least five consecutive matched fixes. Each fix needed a centered four-second speed of 0.5 to 3 m/s from the reference trajectory, outside the stop windows. The motion tracker never received the reference positions or activity labels.
- Counted time and switches only within scored spans. This gave **116 stationary seconds across four stops** and **169 walking seconds across seven spans**. Used the same dwell error and ±2-second directed-transition matching as the [synthetic benchmark](DWELL_BENCHMARK.md). Each grid was scored against reference cells on that grid.

## Results

| Method | Stop false switches | Stop dwell error | Walking missed / reference switches | Walking false switches | Walking dwell error |
|---|---:|---:|---:|---:|---:|
| Quasi-Hex direct | 1 | 25.00% | 21 / 37 | 27 | 36.69% |
| Quasi-Hex fixed | 1 | 25.00% | 32 / 37 | 16 | 61.54% |
| Quasi-Hex adaptive | 1 | 25.00% | 21 / 37 | 20 | 39.05% |
| H3 resolution 12 direct | 2 | 1.72% | 12 / 22 | 13 | 22.49% |
| H3 resolution 13 direct | 8 | 80.17% | 36 / 49 | 45 | 51.48% |
| H3 resolution 13, two-fix | 6 | 81.03% | 34 / 49 | 31 | 52.07% |

Adaptive tracking reduced walking misses on both phones. The Samsung went from 18 to 10 and the OnePlus from 14 to 11. Adaptive made four more false walking switches than fixed tracking, and seven fewer than direct Quasi-Hex. At these four stops, all three Quasi-Hex methods produced the same results. Their 25% stop dwell error shows that an assignment can stay steady in the wrong cell.

Adaptive Quasi-Hex had lower walking dwell error than either resolution-13 H3 baseline on these recordings. The coarser resolution-12 H3 grid had the lowest dwell error. Cell size, boundary placement, phone filtering, and the offset between handset and reference antenna can all affect these scores. The selected spans cover less than five minutes of scored time on one route, so the results have a limited scope.

## Correction with an independently surveyed stop

At the first Samsung stop, all 30 GPS fixes were in neighboring cells. The median phone fix was about 4 m from the reference position. The wrong assignment persisted through the full stop even with direct assignment. This is consistent position bias in this recording, so the GPS-only scores above remain the baseline.

The additional run supplies one known stop coordinate. It is the median of the ambiguity-fixed positions in the authors' separate S1 static landmark survey. The S2 reference traces are still used only for scoring. Every anchored comparator receives the same coordinate and the same mask of confirmed stop fixes.

The stop matcher considers non-moving fixes near exactly one anchor. A fix must be within twice its reported horizontal accuracy, with a minimum radius of 2 m and a maximum of 8 m. A match needs at least three fixes over at least six seconds that stay within 2 m of the first fix in the confirmation window. Gaps over three seconds break a match. Once confirmed, the matching run is assigned to the anchor cell for dwell accounting, including earlier eligible fixes. These corrections leave the adaptive tracker state intact.

| Method with known stop | Stop false switches | Stop dwell error | Walking missed / reference switches | Walking false switches | Walking dwell error |
|---|---:|---:|---:|---:|---:|
| Quasi-Hex fixed | 0 | 0.00% | 32 / 37 | 15 | 60.36% |
| Quasi-Hex adaptive | 0 | 0.00% | 21 / 37 | 19 | 37.28% |
| H3 resolution 12 direct | 2 | 1.72% | 12 / 22 | 13 | 22.49% |
| H3 resolution 13 direct | 7 | 18.10% | 36 / 49 | 44 | 52.07% |
| H3 resolution 13, two-fix | 5 | 18.10% | 34 / 49 | 31 | 52.07% |

The anchor corrected all 29 seconds assigned to the wrong stop cells, and adaptive tracking retained its walking transition count. Fixed tracking also reached zero stop error when given the anchor. This result supports supplying known stop locations when available. Location bias can still put an unanchored stop in a neighboring cell.

## Reproduce

Download the dataset from Zenodo and extract `Android_GNSS_Dataset_Hervanta/S2_dynamic_campus`. The benchmark uses these exact pairs:

| Device | `raw/` file | `_reference/rover/` file |
|---|---|---|
| Samsung A52 | `log_SamsungA52_20230811101903.txt` | `NMND17420010S_2023-08-11_07-29-33.pos` |
| OnePlus Nord 2 | `log_OnePlusNord2_20230811103018.txt` | `NMND17420010S_2023-08-11_07-40-20.pos` |

```bash
python -m pip install -r requirements-benchmark.txt
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus
```

To repeat the anchored run, use `S1_static/_reference/rover/NMND17420010S_2023-08-01_11-57-51.pos` from the same release:

```bash
python -m tools.benchmark_real_dwell path/to/S2_dynamic_campus --anchor-reference path/to/NMND17420010S_2023-08-01_11-57-51.pos
```

The JSON output includes per-phone and aggregate scores. Measured on Windows with Python 3.13.9 and h3-py 4.5.1 (H3 core 4.5.0).
