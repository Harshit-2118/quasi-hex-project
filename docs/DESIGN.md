# Design Notes: Quasi-Hex Global Namer

The current default address format is [three-compound v2](NAMING_V2.md). The phrase-bank math below describes preserved legacy v1.

This document explains *why* the system is built the way it is — the math,
the trade-offs, and the things a reviewer or interviewer would probably ask
about. Timing figures are historical measurements from the reference laptop
(Python 3.12, single core).

---

## 1. Staggered address cells

Earth is divided into latitude rows. The default side parameter of 5 m
gives a row pitch of `side × √3 ≈ 8.66 m`. Each row has its own
column count (`cols = floor(360° / lon_step)`) and is staggered by half
a column on odd rows. Away from the seams and poles, each rectangular
slot is approximately 8.66 m × 8.66 m (75 m²). The last latitude row
is clipped at the pole, and the outer columns close each row at the
antimeridian.

The web maps show a blue hexagonal preview at lower zoom. At zoom 18
and above, the backend supplies each address cell's actual rectangle
to both views. Coordinate encoding, the selected cell outline, and
viewport exports all use the same row and column boundaries.

**Index mapping** is O(1): `row = floor((lat+90)/lat_step)`,
`col = floor((lon+180+offset)/lon_step)`, `index = row_offset[row] + col`.
The row table (2,311,144 rows) is precomputed at startup into two
`array('q')` typed arrays (~38 MB total — a plain Python list of ints
would cost ~180 MB) and row lookup for decoding uses `bisect`.

Measured: **grid construction 1.65 s**, **encode 11 µs**, **decode 11 µs**
per cell (including confidence scoring).

---

## 2. Phrase addresses and legacy compact names

The default grid has `6,800,861,874,583 = 161 × 135,301 × 312,203`
cells. `phrase_names.py` permutes indexes modulo the cell count with a
coprime multiplier and uses those three factors as mixed radices. Each
position has its own range of valid phrase digits. The first phrase has
two words. The second and third phrases add an adverb. Each phrase’s
words reverse to one digit, so every combination across the three banks
has exactly one inverse cell index. Custom grids use a contiguous range
of valid triples when their cell count does not match these radices.

### Legacy base-N encoding

A cell index is encoded in three steps:

1. **Scramble** — `scrambled = (index × 1,000,003) mod n³`. This is a
   bijection (the prime is coprime with `n³`, verified by a test), so
   it is exactly invertible via the modular inverse
   `pow(p, -1, n³)` (Python 3.8+).
2. **Decompose** — the scrambled index is written as 3 digits in base
   `n = 18,947` (the dictionary size).
3. **Map** — each digit selects a dictionary part; the name is the
   concatenation, e.g. `clamroto·parthash·bubblevo`.

**Why scramble?** Without it, consecutive cell indexes would map to
consecutive dictionary entries: neighbouring cells would get names that
share two of their three parts (`…parthash…` twice), which is exactly the
confusable-name failure mode a *spoken* addressing system must avoid.
After scrambling, adjacent cells differ in nearly every character
(verified by `test_nearby_cells_get_different_names`: ≥ 6 of ~22
characters differ). This is the same philosophy as what3words' deliberate
non-proximity, achieved with a single multiply.

**Dictionary size math**: `18,947³ = 6.80 × 10¹² ≥ 6.80 × 10¹²` cells —
just barely enough, by design: `n = ⌈total_cells^(1/3)⌉`.

---

## 3. The dictionary is a prefix-free code (unique decodability)

The 18,947 parts are selected so that **no part is a prefix of another**.
This matters because decoding splits a 18–24 character concatenation back
into three parts. If `abyssmu` and `abyssmuc` were both in the
dictionary, the string `abyssmuc…` could split after 7 or 8 characters,
and a decoder would need backtracking plus a tie-break — and some names
would be genuinely ambiguous (two different cells claiming the same
name).

A prefix-free code has **exactly one** decomposition of any concatenation
(the standard prefix-code uniqueness argument: two different valid
parses would force one codeword to be a prefix of another), so:

* decoding is a **greedy O(1) left-to-right match** — at each position at
  most 3 candidate lengths (6/7/8) need a set lookup, no backtracking;
* a fallback backtracking decoder still exists for custom, non-standard
  dictionaries, and it *raises* on ambiguity instead of guessing.

The generator enforces prefix-freeness by scanning candidates in sorted
order and rejecting any candidate that extends an already-kept part —
a candidate's possible prefixes always sort before it, so one pass
suffices. The property is checked by CI on every push.

Selection is a **seeded random sample** (seed 42) of the prefix-free
pool, not "alphabetically first N": alphabetical selection would fill the
dictionary with a/b-words and make every name start the same way.

---

## 4. Confidence scoring

Phone GPS in a city has 10–50 m horizontal error; cells are 8.66 m wide.
So *any* naming system at this resolution must be honest about
uncertainty. `lat_lon_to_name_with_confidence` reports:

* `distance_to_boundary_m` — planar distance from the point to the
  nearest cell edge (min of the lat/lon edge distances);
* `confidence` — `min(1, (distance / accuracy) / 3)`: full confidence
  once the point is ≥ 3× the GPS accuracy away from any edge;
* `stable` — true when the reported accuracy radius fits within the cell
  and the fix is farther from the nearest edge than the hysteresis buffer.

The `3×` divisor is a heuristic scale. The score does not represent a
calibrated probability. A tracking result that retains the previous
cell across a boundary is flagged unstable.

---

## 5. Hysteresis (Schmitt trigger) for position streams

A raw encoder flips names every time a noisy GPS fix crosses a cell edge.
`encode_with_hysteresis` implements a Schmitt trigger: **stay with the
previous cell until the new position is at least `hysteresis_meters`
inside the new cell** (measured as depth-to-boundary). A guard rejects
"sticky" behaviour after large jumps (> 3 cell diameters), which are
treated as repositioning. `TrackingEncoder` wraps this with the last
cell index for stateful stream use.

`tests/test_hysteresis.py` verifies: wobble across an edge keeps one
name; a deep move adopts the new cell; a 100 km jump never sticks.

---

## 6. Performance envelope (measured)

| Operation | Cost |
|---|---|
| Grid construction (2.31 M rows) | 1.65 s, ~50 MB RSS |
| Encode with confidence | 11 µs |
| Decode name → index | 11 µs |
| `/api/name` (Flask, in-process) | ~220 µs ≈ 4,500 req/s |
| Dictionary | 18,947 parts, 663 KB SQLite |

The web tier is stateless and the dictionary is read-only after startup,
so it scales horizontally under gunicorn workers with no shared state.

---

## 7. Known limitations (and what it would take to fix them)

* **Variable geometry** — the approximation changes near the seams and
  poles. The longitude scale uses a `cos(lat)` floor of 0.001, and Web
  Mercator limits what the map can show near the poles.
* **Dictionary stability** — names are only meaningful within one
  dictionary version (`v1`, seed 42). Regenerating with a different word
  list can change what existing names resolve to. The generator prompts
  before overwriting and stamps version metadata into the database.
  The grid settings also form part of the address format.
* **Verbal confusability** — prefix-freeness removes *parse* ambiguity,
  not *phonetic* ambiguity (`braveclam` vs `graveclam`). Real fix is
  edit-distance-2 filtering (the Levenshtein utility is already in the
  repo and the property is on the roadmap); a BK-tree would make it
  tractable for 19K parts.
* **Reverse geocoding** (`/api/place`) is disabled by default. When
  enabled, it uses public Nominatim with a 5 s timeout and an LRU cache.
