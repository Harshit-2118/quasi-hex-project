"""Benchmark-only H3 geometry adapter for the existing Quasi-Hex tracker.

H3 is imported only on construction. No detector or switching policy is copied:
assign_fixes, TrackingEncoder and encode_with_hysteresis remain the same code.
This adapter supports tracking only, not Quasi-Hex addressing or grid exports.
"""

import math
from functools import lru_cache

from quasi_hex_grid import CellResult, QuasiHexGrid


def segment_distance_m(start, end):
    """Distance from the local origin to a finite line segment in metres."""
    ax, ay = start
    dx, dy = end[0] - ax, end[1] - ay
    length_squared = dx * dx + dy * dy
    fraction = 0 if length_squared == 0 else max(0, min(1, -(ax * dx + ay * dy) / length_squared))
    return math.hypot(ax + fraction * dx, ay + fraction * dy)


class H3TrackingGrid(QuasiHexGrid):
    """Override only the geometry hooks used by the inherited tracking policy."""

    def __init__(self, metric_grid, resolution):
        import h3.api.basic_int as h3

        if resolution not in (12, 13):
            raise ValueError("the comparison supports H3 resolutions 12 and 13")
        self.h3 = h3
        self.resolution = resolution
        self.metric_grid = metric_grid
        self._boundary = lru_cache(maxsize=4096)(h3.cell_to_boundary)
        self.hysteresis_meters = metric_grid.hysteresis_meters
        # Keep the exact same metre-based teleport gate, not an H3-sized gate.
        self.hex_height = metric_grid.hex_height

    def _row_index(self, lat):
        return self.metric_grid._row_index(lat)  # shared coordinate validation only

    def _locate(self, lat, lon):
        return 0, self.lat_lon_to_cell_index(lat, lon)

    def lat_lon_to_cell_index(self, lat, lon):
        self._row_index(lat)
        return self.h3.latlng_to_cell(lat, self._wrap_longitude(lon), self.resolution)

    def cell_index_to_lat_lon(self, index):
        return self.h3.cell_to_latlng(index)

    def cell_index_to_name(self, index, parts=None):
        return format(index, "x")

    def _distance_to_cell_boundary(self, lat, lon, row, col):
        # H3 supplies all vertices, including pentagons and face-crossing cells.
        # The tiny benchmark cells use the same local metre scales as Quasi-Hex.
        boundary = self._boundary(col)
        points = [(self._wrap_longitude(vlon - lon) * self._meters_per_degree_lon(lat),
                   (vlat - lat) * self._meters_per_degree_lat()) for vlat, vlon in boundary]
        return min(segment_distance_m(points[i - 1], point) for i, point in enumerate(points))

    def lat_lon_to_name_with_confidence(self, lat, lon, accuracy_m=5.0, parts=None):
        self._validate_accuracy(accuracy_m)
        index = self.lat_lon_to_cell_index(lat, lon)
        center_lat, center_lon = self.cell_index_to_lat_lon(index)
        depth = self._distance_to_cell_boundary(lat, lon, 0, index)
        stable = depth > self.hysteresis_meters and depth >= accuracy_m
        confidence = self._confidence_for(depth, accuracy_m)
        if not stable:
            confidence = min(confidence, 0.6)
        return CellResult(self.cell_index_to_name(index), index, center_lat, center_lon,
                          round(confidence, 3), round(depth, 1), accuracy_m, stable)
