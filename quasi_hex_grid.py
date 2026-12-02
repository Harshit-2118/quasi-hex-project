"""
quasi_hex_grid.py — core library for the Quasi-Hex global naming system.

Divides Earth into quasi-hexagonal cells of configurable side length
(5 m by default, ~65 m^2) and encodes every cell as a short, memorable
multi-part name (e.g. ``pizzaplumblazebrave``) instead of raw coordinates.

Key ideas
---------
* **Grid** — latitude rows of staggered rectangular cells. Each row has its own
  column count so cells stay roughly square in metres from equator to
  poles. Every cell gets a dense sequential index ``0 .. ~6.8 trillion``.
* **Names** — a cell index is scrambled (bijective modular multiply),
  decomposed into base-N digits, and each digit is mapped to a fused
  word-part from the SQLite dictionary. Nearby cells get completely
  different names, so similar-sounding names are never neighbours.
* **Prefix-free dictionary** — no name part is a prefix of another, which
  makes every name uniquely decodable (see docs/DESIGN.md).
* **Confidence & hysteresis** — encoding reports how far the point is from
  the cell boundary versus the reported GPS accuracy, and a Schmitt-trigger
  hysteresis keeps a wobbling GPS fix from flipping between two names.

The library is pure Python (standard library only) and works offline.
"""

from __future__ import annotations

import math
import sqlite3
import sys
from array import array
from bisect import bisect_right
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from compound_names import CompoundNames
from phrase_names import PhraseNames

__version__ = "1.2.0"

#: Bump this whenever the name dictionary changes in an incompatible way.
#: Names are only stable within one dictionary version.
DICT_VERSION = "v1"


@dataclass
class CellResult:
    """Result of encoding a coordinate to a cell name."""

    name: str
    cell_index: int
    lat: float                    # center latitude of the cell
    lon: float                    # center longitude of the cell
    confidence: float             # 0.0 to 1.0
    distance_to_boundary_m: float # meters to the nearest cell edge
    accuracy_m: float             # reported GPS accuracy
    stable: bool                  # True if the result is reliable

    def to_dict(self) -> dict:
        """JSON-friendly representation shared by the web API and CLI."""
        return {
            "name": self.name,
            "cell_index": self.cell_index,
            "center_lat": self.lat,
            "center_lon": self.lon,
            "confidence": self.confidence,
            "distance_to_boundary_m": self.distance_to_boundary_m,
            "accuracy_m": self.accuracy_m,
            "stable": self.stable,
        }


def load_config_defaults(config_path: str = "config.yaml") -> dict:
    """Read grid/naming/database settings from a YAML file, with defaults.

    Shared by :meth:`QuasiHexGrid.from_config` and the CLI so both honour
    config.yaml. Missing file or PyYAML simply yields the defaults.
    """
    defaults = dict(
        cell_side_meters=5.0,
        parts_per_name=3,
        hysteresis_meters=2.0,
        min_part_length=6,
        max_part_length=8,
        db_path="quasi_hex_names.db",
    )
    try:
        import yaml
        with open(config_path) as f:
            cfg = yaml.safe_load(f) or {}
        grid_cfg = cfg.get("grid", {})
        naming_cfg = cfg.get("naming", {})
        defaults.update({
            "cell_side_meters": grid_cfg.get("cell_side_meters", 5.0),
            "parts_per_name": grid_cfg.get("parts_per_name", 3),
            "hysteresis_meters": grid_cfg.get("hysteresis_meters", 2.0),
            "min_part_length": naming_cfg.get("min_part_length", 6),
            "max_part_length": naming_cfg.get("max_part_length", 8),
            "db_path": cfg.get("database", {}).get("db_path", "quasi_hex_names.db"),
        })
    except ImportError:
        print("PyYAML not installed; using defaults.", file=sys.stderr)
    except FileNotFoundError:
        print(f"Config file {config_path} not found; using defaults.", file=sys.stderr)
    defaults["db_path"] = str(Path(config_path).resolve().parent / defaults["db_path"])
    return defaults


class QuasiHexGrid:
    """
    Divides Earth into quasi-hexagonal cells of configurable side length.
    Encodes each cell index as a multi-part name from fused word-parts.
    """

    # Prime multiplier for index scrambling — nearby cells get wildly
    # different names so they are easy to distinguish verbally. It must be
    # coprime with n^parts for every dictionary size n < SCRAMBLE_PRIME.
    SCRAMBLE_PRIME = 1_000_003

    def __init__(
        self,
        cell_side_meters: float = 5.0,
        parts_per_name: int = 3,
        db_path: str = "quasi_hex_names.db",
        hysteresis_meters: float = 2.0,
        min_part_length: int = 6,
        max_part_length: int = 8,
        verbose: bool = True,
    ):
        self.R = 6_371_000.0
        self.cell_side = float(cell_side_meters)
        self.parts_per_name = int(parts_per_name)
        self.db_path = str(db_path)
        self.hysteresis_meters = float(hysteresis_meters)
        self.min_part_length = int(min_part_length)
        self.max_part_length = int(max_part_length)

        if not math.isfinite(self.cell_side) or self.cell_side <= 0:
            raise ValueError("cell side must be finite and positive")
        if self.parts_per_name < 1:
            raise ValueError("parts per name must be positive")
        if not math.isfinite(self.hysteresis_meters) or self.hysteresis_meters < 0:
            raise ValueError("hysteresis must be finite and non-negative")
        if not 1 <= self.min_part_length <= self.max_part_length:
            raise ValueError("invalid word-part length limits")

        # The historical side parameter sets the pitch of each staggered row.
        self.hex_height = self.cell_side * math.sqrt(3.0)
        self.cell_area = self.hex_height ** 2
        self.lat_step = math.degrees(self.hex_height / self.R)

        self.earth_area = 4.0 * math.pi * (self.R ** 2)
        self.total_cells = int(self.earth_area / self.cell_area)
        self.N_required = math.ceil(self.total_cells ** (1.0 / self.parts_per_name))

        # Row table: number of columns per latitude row plus prefix sums.
        # Typed arrays keep the ~2.3M-row table at ~37 MB instead of ~180 MB
        # of Python int objects, and bisect works on them directly.
        self._rows: array = array("q")
        self._row_offsets: array = array("q")
        self._build_row_table()
        self.phrase_names = PhraseNames(self.total_cells)
        self.compound_names = CompoundNames(self.total_cells)

        # Caches (invalidated by save_name_parts / refresh).
        self._parts_cache: list[str] | None = None
        self._index_cache: tuple[list[str], dict[str, int]] | None = None

        if verbose:
            print(">> Quasi-Hex Grid Created!")
            print(f"Cell side: {self.cell_side} m | Cell area: {self.cell_area:.2f} m^2")
            print(f"Total Cells: {self.total_cells:,}")
            print(f"Name Parts Required ({self.parts_per_name}-part names): {self.N_required:,}")
            print(f"Addressable Cells: {self.N_required ** self.parts_per_name:,}")
            print(f"Hysteresis: {self.hysteresis_meters} m")
            print(f"Rows: {len(self._rows):,}")

    # ------------------------------------------------------------------ #
    # Grid geometry
    # ------------------------------------------------------------------ #
    def _build_row_table(self) -> None:
        """Count columns per latitude row and build prefix-sum offsets."""
        rows, offsets = array("q"), array("q")
        lat = -90.0
        cumulative = 0
        while lat < 90.0:
            lat_center = lat + self.lat_step / 2.0
            lon_scale = max(0.001, math.cos(math.radians(lat_center)))
            lon_step_deg = math.degrees(self.hex_height / (self.R * lon_scale))
            cols_in_row = max(1, int(360.0 / lon_step_deg))
            rows.append(cols_in_row)
            offsets.append(cumulative)
            cumulative += cols_in_row
            lat += self.lat_step

        self._rows = rows
        self._row_offsets = offsets
        self.total_cells = cumulative
        self.N_required = math.ceil(self.total_cells ** (1.0 / self.parts_per_name))

    @staticmethod
    def _wrap_longitude(lon: float) -> float:
        if not math.isfinite(lon):
            raise ValueError("longitude must be finite")
        return ((lon + 180.0) % 360.0) - 180.0

    def _row_index(self, lat: float) -> int:
        if not -90.0 <= lat <= 90.0:
            raise ValueError(f"Latitude {lat} out of range [-90, 90]")
        return min(int((lat + 90.0) / self.lat_step), len(self._rows) - 1)

    def _row_geometry(self, row: int) -> tuple[float, float, float, float]:
        south = -90.0 + row * self.lat_step
        north = min(90.0, -90.0 + (row + 1) * self.lat_step)
        nominal_center = -90.0 + (row + 0.5) * self.lat_step
        lon_scale = max(0.001, math.cos(math.radians(nominal_center)))
        step = math.degrees(self.hex_height / (self.R * lon_scale))
        shift = step * 0.5 if row % 2 else 0.0
        return south, north, step, shift

    def _column_index(self, row: int, lon: float, step: float, shift: float) -> int:
        return min(int((lon + 180.0 + shift) / step), self._rows[row] - 1)

    def _locate(self, lat: float, lon: float) -> tuple[int, int]:
        row = self._row_index(lat)
        lon = self._wrap_longitude(lon)
        _, _, step, shift = self._row_geometry(row)
        return row, self._column_index(row, lon, step, shift)

    def lat_lon_to_cell_index(self, lat: float, lon: float) -> int:
        """Convert lat/lon to a dense sequential cell index."""
        row, col = self._locate(lat, lon)
        return self._row_offsets[row] + col

    def _index_to_row_column(self, index: int) -> tuple[int, int]:
        if not 0 <= index < self.total_cells:
            raise ValueError(f"Cell index {index} out of range [0, {self.total_cells})")
        row = bisect_right(self._row_offsets, index) - 1
        return row, index - self._row_offsets[row]

    def _column_bounds(self, row: int, col: int, step: float, shift: float):
        west = -180.0 if col == 0 else -180.0 + col * step - shift
        east = 180.0 if col == self._rows[row] - 1 else -180.0 + (col + 1) * step - shift
        return west, east

    def cell_bounds(self, index: int) -> tuple[float, float, float, float]:
        """Return the encoder's cell edges as (south, west, north, east)."""
        row, col = self._index_to_row_column(index)
        south, north, step, shift = self._row_geometry(row)
        west, east = self._column_bounds(row, col, step, shift)
        return south, west, north, east

    def cell_index_to_lat_lon(self, index: int) -> tuple[float, float]:
        """Return the latitude/longitude center of a cell index."""
        south, west, north, east = self.cell_bounds(index)
        return (south + north) / 2.0, (west + east) / 2.0

    def cells_in_bounds(self, south, west, north, east):
        """Yield indexes and bounds of intersecting cells, with positive-area overlap."""
        first_row, last_row = self._row_index(south), self._row_index(north)
        for row in range(first_row, last_row + 1):
            bottom, top, step, shift = self._row_geometry(row)
            if bottom >= north or top <= south:
                continue
            first_col = self._column_index(row, west, step, shift)
            last_col = self._column_index(row, east, step, shift)
            for col in range(first_col, last_col + 1):
                left, right = self._column_bounds(row, col, step, shift)
                if left < east and right > west:
                    yield self._row_offsets[row] + col, (bottom, left, top, right)

    # ------------------------------------------------------------------ #
    # Name-part storage
    # ------------------------------------------------------------------ #
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_name_parts_table(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS name_parts (
                    id INTEGER PRIMARY KEY,
                    part_text TEXT UNIQUE NOT NULL
                )
                """
            )

    def load_name_parts(self, refresh: bool = False) -> list[str]:
        """Load the ordered name-part list (cached after the first call)."""
        if self._parts_cache is not None and not refresh:
            return self._parts_cache
        self.ensure_name_parts_table()
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT part_text FROM name_parts ORDER BY id"
            ).fetchall()
        self._parts_cache = [r["part_text"] for r in rows]
        self._index_cache = None
        return self._parts_cache

    def save_name_parts(self, parts: list[str]) -> None:
        """Replace the name_parts table contents (idempotent)."""
        self.ensure_name_parts_table()
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM name_parts")
            conn.executemany(
                "INSERT INTO name_parts (id, part_text) VALUES (?, ?)",
                [(i, p) for i, p in enumerate(parts)],
            )
        self._parts_cache = None
        self._index_cache = None

    def _index_of(self, parts: list[str]) -> dict[str, int]:
        """part -> digit mapping, cached per parts-list identity."""
        if self._index_cache is not None and self._index_cache[0] is parts:
            return self._index_cache[1]
        mapping = {p: i for i, p in enumerate(parts)}
        self._index_cache = (parts, mapping)
        return mapping

    # ------------------------------------------------------------------ #
    # Index scrambling
    # ------------------------------------------------------------------ #
    def _scramble_index(self, index: int, max_index: int) -> int:
        """Scramble a sequential cell index so nearby cells get different names."""
        return (index * self.SCRAMBLE_PRIME) % max_index

    def _unscramble_index(self, scrambled: int, max_index: int) -> int:
        """Reverse the scrambling to recover the original cell index."""
        inv = pow(self.SCRAMBLE_PRIME, -1, max_index)
        return (scrambled * inv) % max_index

    # ------------------------------------------------------------------ #
    # Encoding / decoding
    # ------------------------------------------------------------------ #
    def dictionary_capacity(self, parts: list[str]) -> int:
        capacity = len(parts) ** self.parts_per_name
        if capacity < self.total_cells:
            raise ValueError("dictionary is too small for the configured grid")
        if math.gcd(self.SCRAMBLE_PRIME, capacity) != 1:
            raise ValueError("dictionary size is incompatible with index scrambling")
        return capacity

    def _encode_index(self, index: int, parts: list[str]) -> str:
        n = len(parts)
        if n == 0:
            raise ValueError("No name parts available; generate names first.")
        if not 0 <= index < self.total_cells:
            raise ValueError(f"Cell index {index} out of range.")

        max_index = self.dictionary_capacity(parts)
        scrambled = self._scramble_index(index, max_index)

        # Decompose the scrambled index into `parts_per_name` digits base-n.
        digits = []
        remaining = scrambled
        for _ in range(self.parts_per_name):
            digits.append(remaining % n)
            remaining //= n
        digits.reverse()
        return "".join(parts[d] for d in digits)

    @staticmethod
    def _normalize_name(name: str) -> str:
        """Lowercase and drop separators (spaces, dots, hyphens, underscores)."""
        return "".join(c for c in name.strip().lower() if c not in " .-_")

    def _decode_name(self, name: str, parts: list[str]) -> int:
        """Recover the cell index from a multi-part name.

        Tries an O(1) greedy prefix match first — valid without backtracking
        because the dictionary is prefix-free (a prefix-free code is uniquely
        decodable). Falls back to exhaustive backtracking for custom,
        non-prefix-free dictionaries, and raises on genuinely ambiguous names.
        """
        n = len(parts)
        if n == 0:
            raise ValueError("No name parts available; generate names first.")

        name = self._normalize_name(name)
        lo, hi = self.min_part_length, self.max_part_length
        if not lo * self.parts_per_name <= len(name) <= hi * self.parts_per_name:
            raise ValueError(
                f"Name '{name}' has an invalid length "
                f"(expected {lo * self.parts_per_name}-{hi * self.parts_per_name} characters)."
            )
        index_of = self._index_of(parts)
        max_index = self.dictionary_capacity(parts)

        # --- Fast path: greedy left-to-right prefix match ---------------- #
        digits: list[int] = []
        pos = 0
        for _ in range(self.parts_per_name):
            for length in range(lo, min(hi, len(name) - pos) + 1):
                chunk = name[pos:pos + length]
                if chunk in index_of:
                    digits.append(index_of[chunk])
                    pos += length
                    break
            else:
                digits = []
                break
        if digits and pos == len(name):
            scrambled = 0
            for d in digits:
                scrambled = scrambled * n + d
            original = self._unscramble_index(scrambled, max_index)
            if original < self.total_cells:
                return original

        # --- Fallback: exhaustive backtracking --------------------------- #
        found: set = set()
        name_len = len(name)

        def backtrack(p: int, parts_left: int, acc: list[int]) -> None:
            if len(found) > 1:  # ambiguity detected — stop early
                return
            if parts_left == 0:
                if p == name_len:
                    scrambled = 0
                    for d in acc:
                        scrambled = scrambled * n + d
                    original = self._unscramble_index(scrambled, max_index)
                    if original < self.total_cells:
                        found.add(original)
                return
            for end in range(p + 1, name_len - parts_left + 2):
                chunk = name[p:end]
                if chunk in index_of:
                    backtrack(end, parts_left - 1, acc + [index_of[chunk]])

        backtrack(0, self.parts_per_name, [])
        if len(found) > 1:
            raise ValueError(
                f"Name '{name}' is ambiguous — it decodes to multiple cells. "
                "The dictionary contains prefix collisions."
            )
        if not found:
            raise ValueError(
                f"Name '{name}' not found in the name-part dictionary."
            )
        return found.pop()

    def cell_index_to_name(self, index: int, parts: list[str] | None = None) -> str:
        if parts is None:
            parts = self.load_name_parts()
        return self._encode_index(index, parts)

    def name_to_cell_index(self, name: str, parts: list[str] | None = None) -> int:
        if "/" in name:
            return self.phrase_names.decode(name)
        tokens = [token.strip() for token in name.strip().split(".")]
        if name.strip().lower().startswith("v2:") or (len(tokens) == 3 and all(len(t) >= 9 for t in tokens)):
            return self.compound_names.decode(name)
        if parts is None:
            parts = self.load_name_parts()
        return self._decode_name(name, parts)

    def cell_index_to_address(self, index: int) -> str:
        """Return the canonical v2 three-compound address."""
        return self.compound_names.encode(index)

    def lat_lon_to_address(self, lat: float, lon: float) -> str:
        return self.cell_index_to_address(self.lat_lon_to_cell_index(lat, lon))

    def cell_index_to_phrase_name(self, index: int) -> str:
        return self.phrase_names.encode(index)

    def lat_lon_to_phrase_name(self, lat: float, lon: float) -> str:
        return self.cell_index_to_phrase_name(self.lat_lon_to_cell_index(lat, lon))

    def lat_lon_to_name(self, lat: float, lon: float, parts: list[str] | None = None) -> str:
        idx = self.lat_lon_to_cell_index(lat, lon)
        return self.cell_index_to_name(idx, parts)

    def name_to_lat_lon(self, name: str, parts: list[str] | None = None) -> tuple[float, float]:
        idx = self.name_to_cell_index(name, parts)
        return self.cell_index_to_lat_lon(idx)

    # ------------------------------------------------------------------ #
    # Confidence & hysteresis
    # ------------------------------------------------------------------ #
    @staticmethod
    def _meters_per_degree_lat() -> float:
        return 111_320.0

    @staticmethod
    def _meters_per_degree_lon(lat: float) -> float:
        return 111_320.0 * math.cos(math.radians(lat))

    def _distance_to_cell_boundary(self, lat: float, lon: float, row: int, col: int) -> float:
        """
        Distance (meters) from (lat, lon) to the nearest edge of its cell.
        Planar approximation within a ~65 m^2 cell — using local meters-per-degree scaling.
        """
        south, north, step, shift = self._row_geometry(row)
        west, east = self._column_bounds(row, col, step, shift)
        lon = self._wrap_longitude(lon)
        d_lat = min(lat - south, north - lat) * self._meters_per_degree_lat()
        d_lon = min(lon - west, east - lon) * self._meters_per_degree_lon(lat)
        return max(0.0, min(d_lat, d_lon))

    @staticmethod
    def _validate_accuracy(accuracy_m: float) -> None:
        if not math.isfinite(accuracy_m) or accuracy_m < 0:
            raise ValueError("accuracy must be finite and non-negative")

    def _confidence_for(self, dist_to_boundary: float, accuracy_m: float) -> float:
        """Confidence rises linearly to 1.0 as the distance to the nearest
        cell edge reaches 3x the reported GPS accuracy."""
        if accuracy_m == 0:
            return float(dist_to_boundary > 0)
        return min(1.0, (dist_to_boundary / accuracy_m) / 3.0)

    def lat_lon_to_name_with_confidence(
        self,
        lat: float,
        lon: float,
        accuracy_m: float = 5.0,
        parts: list[str] | None = None,
    ) -> CellResult:
        """
        Encode lat/lon to a name with confidence scoring.

        A fix is stable when its accuracy radius fits inside the cell and
        its position is beyond the configured hysteresis buffer.
        """
        self._validate_accuracy(accuracy_m)
        row, col = self._locate(lat, lon)
        idx = self._row_offsets[row] + col
        name = self.cell_index_to_name(idx, parts)
        center_lat, center_lon = self.cell_index_to_lat_lon(idx)

        dist_to_boundary = self._distance_to_cell_boundary(lat, lon, row, col)
        confidence = self._confidence_for(dist_to_boundary, accuracy_m)

        stable = dist_to_boundary > self.hysteresis_meters and dist_to_boundary >= accuracy_m
        if not stable:
            confidence = min(confidence, 0.6)

        return CellResult(
            name=name,
            cell_index=idx,
            lat=center_lat,
            lon=center_lon,
            confidence=round(confidence, 3),
            distance_to_boundary_m=round(dist_to_boundary, 1),
            accuracy_m=accuracy_m,
            stable=stable,
        )

    def _planar_distance_m(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Rough planar distance in meters (fine for sub-100 m checks)."""
        d_lat = (lat2 - lat1) * self._meters_per_degree_lat()
        d_lon = self._wrap_longitude(lon2 - lon1) * self._meters_per_degree_lon(lat1)
        return math.hypot(d_lat, d_lon)

    def encode_with_hysteresis(
        self,
        lat: float,
        lon: float,
        last_cell_index: int | None = None,
        accuracy_m: float = 5.0,
        parts: list[str] | None = None,
        *,
        hysteresis_meters: float | None = None,
    ) -> CellResult:
        """
        Schmitt-trigger encoding for position streams.

        Keeps the previous cell until the new position is at least
        `hysteresis_meters` *inside* the new cell, so a GPS fix wobbling
        across a cell edge does not flip between two names. Hysteresis is
        only applied when the previous cell is a plausible neighbour (the
        point is within ~3 cell diameters of its center); larger jumps are
        treated as repositioning and encoded normally.

        Timestamped trackers can override the switch buffer for a fix.
        """
        self._validate_accuracy(accuracy_m)
        buffer = self.hysteresis_meters if hysteresis_meters is None else hysteresis_meters
        if not math.isfinite(buffer) or buffer < 0:
            raise ValueError("hysteresis must be finite and non-negative")
        new_index = self.lat_lon_to_cell_index(lat, lon)

        if last_cell_index is not None and last_cell_index != new_index:
            prev_lat, prev_lon = self.cell_index_to_lat_lon(last_cell_index)
            jump_m = self._planar_distance_m(prev_lat, prev_lon, lat, lon)
            plausible_neighbour = jump_m <= 3.0 * self.hex_height + buffer

            if plausible_neighbour:
                row, col = self._locate(lat, lon)
                depth_into_new = self._distance_to_cell_boundary(lat, lon, row, col)
                if depth_into_new <= buffer:
                    # Wobble across an edge: keep the previous name, but
                    # report low confidence and unstable=True.
                    name = self.cell_index_to_name(last_cell_index, parts)
                    return CellResult(
                        name=name,
                        cell_index=last_cell_index,
                        lat=prev_lat,
                        lon=prev_lon,
                        confidence=0.5,
                        distance_to_boundary_m=round(depth_into_new, 1),
                        accuracy_m=accuracy_m,
                        stable=False,
                    )

        return self.lat_lon_to_name_with_confidence(lat, lon, accuracy_m, parts)

    @classmethod
    def from_config(
        cls,
        config_path: str = "config.yaml",
        verbose: bool = True,
    ) -> QuasiHexGrid:
        """Create a QuasiHexGrid from a YAML config file (with defaults)."""
        return cls(verbose=verbose, **load_config_defaults(config_path))


class TrackingEncoder:
    """
    Stateful encoder for GPS position streams.

    Wraps a :class:`QuasiHexGrid` and applies cell-boundary hysteresis, so a
    noisy position feed walking along a cell edge yields one stable name
    instead of flickering between two.

    Example::

        enc = TrackingEncoder(grid)
        for lat, lon in gps_stream:
            result = enc.update(lat, lon, accuracy_m=8.0)
            print(result.name, result.stable)
    """

    def __init__(self, grid: QuasiHexGrid, accuracy_m: float = 5.0):
        self.grid = grid
        self.default_accuracy_m = accuracy_m
        self._current_index: int | None = None

    @property
    def current_cell_index(self) -> int | None:
        return self._current_index

    def reset(self) -> None:
        """Forget the current cell (e.g. after a known repositioning)."""
        self._current_index = None

    def update(
        self,
        lat: float,
        lon: float,
        accuracy_m: float | None = None,
        *,
        hysteresis_meters: float | None = None,
    ) -> CellResult:
        """Encode the next position, applying hysteresis against the last."""
        result = self.grid.encode_with_hysteresis(
            lat,
            lon,
            last_cell_index=self._current_index,
            accuracy_m=accuracy_m if accuracy_m is not None else self.default_accuracy_m,
            hysteresis_meters=hysteresis_meters,
        )
        self._current_index = result.cell_index
        return result


if __name__ == "__main__":
    grid = QuasiHexGrid(cell_side_meters=5.0, parts_per_name=3)
    print(f"\nTotal cells (geometric): {grid.total_cells:,}")
    print(f"Name parts required:     {grid.N_required:,}")
    print(f"Addressable cells:       {grid.N_required ** grid.parts_per_name:,}")

    nyc_idx = grid.lat_lon_to_cell_index(40.7128, -74.0060)
    print(f"\nNYC cell index: {nyc_idx:,}")
    lat, lon = grid.cell_index_to_lat_lon(nyc_idx)
    print(f"Round-trip coords: {lat:.6f}, {lon:.6f}")

    result = grid.lat_lon_to_name_with_confidence(40.7128, -74.0060, accuracy_m=5.0)
    print("\nConfidence demo (NYC, 5m accuracy):")
    print(f"  Name: {result.name}")
    print(f"  Confidence: {result.confidence}")
    print(f"  Distance to boundary: {result.distance_to_boundary_m} m")
    print(f"  Stable: {result.stable}")

    print("\nHysteresis demo (edge wobble):")
    enc = TrackingEncoder(grid)
    r1 = enc.update(40.7128, -74.0060)
    print(f"  initial:  {r1.name} (cell {r1.cell_index})")
    r2 = enc.update(40.7128, -74.0060 + 0.00001)
    print(f"  wobble:   {r2.name} (cell {r2.cell_index}, stable={r2.stable})")
