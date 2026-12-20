# Quasi-Hex Global Namer

Quasi-Hex gives each of 6.8 trillion grid cells a reversible three-word address. For example, `40.7128, -74.0060` becomes **`cheddarpuma.happyonyx.toffeelantern`**. Decoding identifies the cell and its center. It cannot recover the precise point inside the cell. [Legacy phrases and compact aliases still work](docs/NAMING_V2.md).

**Check the pin after typing an address.** The vocabulary contains 2,330 pairs of valid words that differ by one letter. For example, replacing `bongolion` with `bongoloon` in `bongolion.happyonyx.toffeelantern` produces a valid address for a different cell.

The Python encoder and bundled SQLite dictionary work locally without an API key. A Flask API and two Leaflet map views expose the same locations and boundaries. The encoder reports how close a GPS fix is to a cell edge, and a stateful tracking encoder can hold the previous name through small jumps at a boundary.

## Demo

**[Try the hosted v1 map](https://quasi-hex-demo.onrender.com)** to look up legacy phrases. For the three-word example above, [run v2 locally](#quick-start). Automatic deployment is off. The two versions use the same grid.

[Deploy a free live demo on Render](https://render.com/deploy?repo=https://github.com/Harshit-2118/quasi-hex-project). See [deployment instructions and verification](docs/DEPLOYMENT.md). The Free plan sleeps when idle, so a first visit can take time to wake the service.

The screenshots and walkthrough below show legacy v1 naming.

![Legacy phrase lookup on the map](screenshots/main-map.jpg)

The [animated walkthrough](screenshots/walkthrough.gif) shows phrase lookup, the address grid, a cell click, and a CLI dwell summary. It uses captured browser states and actual CLI output. The sample track covers a stationary 10-second interval.

| Address boundaries and cell selection | Dwell analysis |
|---|---|
| ![Selected cell with its phrase address](screenshots/hexagon-view.jpg) | ![CLI dwell report](screenshots/dwell-cli.png) |

## Evaluation

The tracker adds conservative stop recovery and optional **independent-stop bias calibration**. GPS-only Quasi-Hex scores are preserved. With the same known stop, calibration reduces walking misses from **21/37 to 19/37**, dwell error from **37.28% to 36.69%**, and false switches from **19 to 18**; anchored stop error stays at 0%. Persistent GPS-only stop bias remains unresolved. See [the revised comparison, rejected approaches, and r12 explanation](docs/TRACKER_IMPROVEMENTS.md).

The preserved **legacy v1** phrase banks use **100% of their defined address space**. Current v2 uses 18,947 compound tokens with **99.98678%** utilization of possible triples. The product `161 × 135,301 × 312,203` equals the default grid's **6,800,861,874,583 cells**. Address assignments reverse to the same cell indexes.

The same adaptive motion detector and cell-switching policy now run on Quasi-Hex and H3. Every method receives identical synthetic and real GPS traces. On the two real phone recordings, the GPS-only results are:

| Metric | Quasi-Hex adaptive | H3 r13 adaptive | H3 r12 adaptive, coarser |
|---|---:|---:|---:|
| Walking cell-dwell error | 39.05% | 55.03% | 20.71% |
| Walking wrong-cell time | 50.30% | 62.13% | 26.04% |
| Walking mean position-to-cell-center error | 6.45 m | 5.68 m | 7.69 m |
| Walking missed / reference transitions | 21 / 37 | 39 / 49 | 10 / 22 |
| Walking false transitions | 20 | 35 | 10 |
| Stop cell-dwell error | 25.00% | 59.48% | 0.00% |

Quasi-Hex has lower walking cell-dwell error than H3 r13 on each phone and all three synthetic seeds. H3 r13 has lower mean walking center error. H3 r12 has lower native-cell dwell error at a coarser spatial scale. These metrics measure different tradeoffs, and cell areas and boundary placement differ. The real sample covers only 116 stop seconds and 169 walking seconds on one route, so it does not establish general superiority.

An independent surveyed stop reduces Quasi-Hex stop-cell error to 0%, while preserving its 21/37 walking misses. That result uses extra location information and retrospective confirmation; it is not GPS-only tracking.

See the **[same-tracker comparison and improvement priorities](docs/SAME_TRACKER_BENCHMARK.md)** for per-phone results, all baselines, three seeds, source fingerprints and reproduction commands. The original [synthetic](docs/DWELL_BENCHMARK.md) and [real GPS](docs/REAL_DWELL_BENCHMARK.md) benchmark notes are retained.

## Quick start

From the repository root, use Python 3.10 or newer.

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**macOS or Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open `http://127.0.0.1:5000`. Click the map to get three compounds, look up a current or legacy name, or turn on **Show grid**. Blue hexagons are a zoomed-out preview. Starting at zoom 18, red rectangles trace the actual address boundaries. **Open detailed grid** opens a close-up where clicking a location outlines the exact encoder cell.

The web map loads Leaflet and OpenStreetMap tiles over the network. Its installable app shell has a service worker. Fully offline encoding and lookup are available through the Python library and CLI.

### CLI and Docker

Use the Python executable from your virtual environment for these commands:

```bash
python quasi_hex_cli.py encode 40.7128 -74.0060 --accuracy 5 --json
python quasi_hex_cli.py decode "cheddarpuma.happyonyx.toffeelantern" --json
python quasi_hex_cli.py decode "fishing walrus / merrily jumping halibut / steadily applauding boulder" --json
python quasi_hex_cli.py info
```

```bash
docker build -t quasi-hex .
docker run --rm -p 5000:5000 quasi-hex
```

The Docker image runs Gunicorn as an unprivileged user and probes `/api/health`. Both use the `PORT` environment variable (default 5000). GitHub CI builds the image and checks HTTP behavior and container health on ports 5000 and 10000. See [Docker verification](docs/DEPLOYMENT.md#docker-verification).

### GPS dwell time by cell

Pass one track as a UTF-8 CSV with `timestamp_s`, `lat`, `lon`, and optional `accuracy_m`. Use strictly increasing elapsed seconds or Unix timestamps in seconds. Blank or omitted accuracy defaults to 5 m.

```csv
timestamp_s,lat,lon,accuracy_m
0,40.71283361,-74.00595517,2
5,40.71283361,-74.00595517,2
10,40.71283361,-74.00595517,2
```

```bash
python quasi_hex_cli.py dwell track.csv --json
```

The command assigns each interval to the tracked cell at its starting fix. It reports dwell seconds and uncertain seconds by phrase address, plus counts of tracked and uncertain transitions and time classified as moving. The tracker keeps the configured boundary buffer when stopped and uses one quarter of it during detected movement. With the default config, the buffer drops from 2 m to 0.5 m while moving.

Intervals longer than 30 seconds are skipped and reset the tracker. Override that threshold with `--max-gap-seconds`. The final fix adds no duration on its own. The same analysis is available in Python as `quasi_hex_dwell.dwell_by_cell`.

If you have independently known stop locations, pass a CSV with `lat` and `lon` columns:

```bash
python quasi_hex_cli.py dwell track.csv --stop-anchors stops.csv --json
```

The optional stop matching uses repeated quiet fixes near a unique supplied location and reports `anchored_seconds`. The report can use later fixes to confirm an earlier part of the same stop. Moving fixes keep their tracked assignments. If only biased GPS readings are available, the tracker can still settle in a neighboring cell.

For a known stop whose GPS offset may persist briefly after departure, explicitly opt in:

```bash
python quasi_hex_cli.py dwell track.csv --stop-anchors stops.csv --calibrate-stop-bias --json
```

Calibration uses six seconds of quiet GPS observations at a unique independent anchor. It expires after 60 seconds and resets on long gaps or repositioning. GNSS bias can drift, so the option is off by default. The report exposes `bias_corrected_seconds`, `uncertain_stopped_seconds`, and `stop_recoveries`.

For comparisons with H3, see the [synthetic dwell benchmark](docs/DWELL_BENCHMARK.md) and [real GPS benchmark](docs/REAL_DWELL_BENCHMARK.md).

## How the addressing works

1. **Locate the cell.** A fixed grid of staggered latitude rows gives each rectangular cell a dense integer index. With the shipped settings there are 6,800,861,874,583 indexes. The historical `cell_side_meters: 5.0` setting gives an approximately 8.66 m row pitch and nominal 75 m² interior slots. Cell dimensions vary near the poles and at the longitude seam.
2. **Encode the index.** V2 reversibly permutes the index and selects three words from the frozen 18,947-entry compound vocabulary. Its capacity is 6,801,760,964,123 triples, with 899,089,540 unused (about 0.01322%). The older mixed-radix phrase encoder remains available for exact v1 compatibility. [Naming details](docs/NAMING_V2.md)
3. **Interpret the GPS fix.** The confidence score is a heuristic derived from the reported accuracy and distance to the nearest boundary. A fix is stable when its accuracy radius fits inside the cell and it is beyond the hysteresis buffer. `TrackingEncoder` can retain the previous name until a nearby fix moves far enough into its new cell.

For the math, performance notes, and limitations, see [design notes](docs/DESIGN.md).

### Address space and related systems

| System | Address format | Grid | Unused combinations |
|---|---|---|---|
| Quasi-Hex v2 | Three compound tokens | 6,800,861,874,583 default cells | 899,089,540 of 6,801,760,964,123 triples (about 0.01322%) |
| Quasi-Hex legacy v1 | Three phrases (eight words total) | 6,800,861,874,583 cells in the default grid | **0** across the three defined phrase banks |
| what3words | Three words | About 57 trillion 3 m × 3 m squares | **Estimated 7 trillion (about 11%)** of 64 trillion possible three-word combinations |

**Legacy v1 math.** The three phrase banks contain 161, 135,301, and 312,203 choices. Their product is `161 × 135,301 × 312,203 = 6,800,861,874,583`. The mixed-radix encoder maps these combinations one-to-one to the default grid, so `6,800,861,874,583 / 6,800,861,874,583 = 100%`. A phrase substitution that stays within the same bank can therefore resolve to a different cell. [Design notes](docs/DESIGN.md#2-phrase-addresses-and-legacy-compact-names)

**what3words estimate.** Using the company's rounded figures, `64 trillion − 57 trillion ≈ 7 trillion` and `7 / 64 ≈ 10.9%`. This estimates spare capacity from the published totals. [what3words on its address capacity](https://support.what3words.com/en/articles/1520514)

[H3](https://h3geo.org/docs/) is a hierarchical spatial index originally developed at Uber. Quasi-Hex explores local, reversible phrase addresses and makes GPS uncertainty visible in a fixed-resolution grid.

## API

```bash
curl -H 'Content-Type: application/json' -d '{"lat":0,"lon":0,"accuracy":5}' http://127.0.0.1:5000/api/name
curl -H 'Content-Type: application/json' -d '{"name":"magicpumpkin.wackyplum.wonkypine"}' http://127.0.0.1:5000/api/lookup
```

Use `curl.exe` in Windows PowerShell if `curl` resolves to an alias.

Prefer JSON **POST** bodies for `/api/name`, `/api/lookup`, `/api/grid`,
`/api/export/geojson`, `/api/export/csv` and `/api/place`. Use the same parameter
names shown below. Existing GET clients remain supported, but their query strings
can disclose locations to URL logs/history. All `/api/*` responses (including
errors and health) and map pages use `Cache-Control: no-store`.

The browser UI uses POST bodies, opens detailed maps via form POST, and downloads
exports from blob URLs. It no longer writes a location permalink. Incoming legacy
links still resolve and have known location query fields removed from the current
URL when JavaScript runs. This does not erase old history/shared links or control
provider logs, browser form/session state or third-party map requests. See the
[privacy patch verification and rollback](docs/LOCATION_PRIVACY.md).

| Endpoint | Behavior |
|---|---|
| `GET /api/name?lat=…&lon=…&accuracy=…` | Returns the name, cell center, boundaries, and GPS confidence. Accuracy defaults to 5 m and must be finite and non-negative. Longitudes wrap. |
| `GET /api/lookup?name=…` | Returns the center and bounds for compounds, v1 slash phrases, or compact aliases. Accepts case and whitespace variations. |
| `POST /api/batch` | Accepts a `points` array of up to 1,000 coordinate objects. Each result includes its input index and either an address or an error. |
| `GET /api/grid?south=…&west=…&north=…&east=…` | Returns rectangles that intersect the viewport. Bounds are `[south, west, north, east]`. |
| `GET /api/export/geojson` and `GET /api/export/csv` | Use the same viewport parameters and export cells whose centers are inside the bounds. GeoJSON uses `[lon, lat]` point coordinates. |
| `GET /api/health` | Returns app, phrase, and dictionary versions, plus the number of valid phrase addresses. |
| `GET /api/place?lat=…&lon=…` | Optional reverse lookup via public Nominatim. Returns HTTP 404 by default. |

For viewport requests, set `west > east` to cross the antimeridian. The grid and exports return up to 3,000 cells and indicate whether results were truncated. CSV exposes this via `X-Truncated`.

API responses, GeoJSON properties, and CLI JSON use `name` for the canonical v2 compound address. Encoding/lookup JSON also includes `legacy_phrase_name`, `compact_name`, and `address_version`. CSV exports the compound address in its `name` column. The Python library exposes `lat_lon_to_address` for v2, retains `lat_lon_to_phrase_name` for v1, and accepts all formats in `name_to_lat_lon`.

## Configuration and tests

The CLI and web app read `config.yaml`. Relative dictionary paths resolve next to the config file. Keep the shipped grid, phrase vocabulary, and dictionary together to preserve v1 addresses. A custom grid can have a different cell count, so its phrase format uses only the combinations that correspond to its cell indexes. Changing grid geometry changes what the addresses resolve to. A config with insufficient compact dictionary capacity fails instead of producing duplicate names.

Reverse geocoding is off by default. For a deployment that meets the provider's usage policy, set `reverse_geocoding.enabled: true` in `config.yaml` and restart the app. The map leaves reverse lookup to callers of `/api/place`. [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
ruff check .
```

The tests cover encoding and decoding, dictionary integrity, GPS hysteresis, API validation, cell geometry, viewport exports, and the CLI. The GitHub Actions workflow runs lint and tests on Linux with Python 3.10 and 3.12, plus Docker build and smoke checks.

The unused Gunicorn management socket is disabled in the hosted/container config.
See [control-socket tests and rollback](docs/GUNICORN_CONTROL_SOCKET.md) for the
permission-error regression, Linux lifecycle checks and deployment verification.

A fresh Windows virtual environment on Python 3.13.9 passed all 94 tests, Ruff, and dependency consistency checks. The published Linux CI matrix passed on Python 3.10 and 3.12. Local browser checks verified tiles, phrase lookup, and cell selection. All 97 tests passed in Linux CI, and Docker builds, HTTP smoke checks, and container health checks passed on ports 5000 and 10000. The Render demo was verified on December 2, 2026, with live tiles, phrase lookup, map clicks, and detailed cell selection.

The tracker and benchmark changes passed **121 tests** and Ruff with the optional H3 dependency installed. The benchmark CI job runs all tests with optional H3 installed and replays the synthetic comparison.

[MIT License](LICENSE)

[View this project in Harshit Upadhyay’s portfolio](https://harshit-2118.github.io/#quasi-hex-project)
