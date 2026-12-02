"""Geometry and state-reset checks for the shared H3 benchmark tracker."""

import math

import pytest

from quasi_hex_dwell import GPSFix, assign_fixes
from quasi_hex_grid import QuasiHexGrid, TrackingEncoder
from tools.benchmark_dwell import Score
from tools.h3_tracking import H3TrackingGrid, segment_distance_m

pytest.importorskip("h3")


@pytest.mark.parametrize("resolution", [12, 13])
def test_h3_uses_the_existing_policy_and_exact_boundary_depth(grid, resolution):
    adapter = H3TrackingGrid(grid, resolution)
    assert H3TrackingGrid.encode_with_hysteresis is QuasiHexGrid.encode_with_hysteresis
    assert adapter.hex_height == grid.hex_height
    origin = adapter.lat_lon_to_cell_index(40.7128, -74.006)
    center = adapter.cell_index_to_lat_lon(origin)
    neighbor = next(c for c in adapter.h3.grid_disk(origin, 1) if c != origin)
    edge = adapter.h3.cells_to_directed_edge(origin, neighbor)
    vertices = adapter.h3.directed_edge_to_boundary(edge)
    midpoint = tuple((vertices[0][i] + vertices[-1][i]) / 2 for i in (0, 1))
    assert adapter._distance_to_cell_boundary(*midpoint, 0, origin) < 0.001
    assert adapter._distance_to_cell_boundary(*center, 0, origin) > 2
    other_center = adapter.cell_index_to_lat_lon(neighbor)
    across = tuple(midpoint[i] + 0.01 * (other_center[i] - midpoint[i]) for i in (0, 1))
    assert adapter.lat_lon_to_cell_index(*across) == neighbor
    tracker = TrackingEncoder(adapter)
    assert tracker.update(*center).cell_index == origin
    assert tracker.update(*across).cell_index == origin
    assert tracker.update(*other_center).cell_index == neighbor


@pytest.mark.parametrize("resolution", [12, 13])
def test_h3_and_quasi_receive_identical_motion_and_gap_decisions(grid, resolution):
    lat, lon = 40.7128, -74.006
    step = 1.2 / grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(t, lat, lon + min(t, 30) * step, 3) for t in range(61)]
    fixes.append(GPSFix(100, lat, lon, 3))
    quasi = list(assign_fixes(grid, fixes))
    adapter = H3TrackingGrid(grid, resolution)
    h3 = list(assign_fixes(adapter, fixes))
    assert [(f.moving, f.after_gap, f.elapsed_s) for f in h3] == [
        (f.moving, f.after_gap, f.elapsed_s) for f in quasi
    ]
    assert any(f.moving for f in h3)
    assert h3[-1].after_gap and not h3[-1].moving
    assert h3[-1].cell_index == adapter.lat_lon_to_cell_index(lat, lon)


@pytest.mark.parametrize("resolution", [12, 13])
def test_h3_pentagon_boundary_uses_all_supplied_vertices(grid, resolution):
    adapter = H3TrackingGrid(grid, resolution)
    cell = adapter.h3.get_pentagons(resolution)[0]
    lat, lon = adapter.cell_index_to_lat_lon(cell)
    assert adapter.lat_lon_to_cell_index(lat, lon) == cell
    assert 0 < adapter._distance_to_cell_boundary(lat, lon, 0, cell) < 100
    vertex = adapter._boundary(cell)[0]
    assert adapter._distance_to_cell_boundary(*vertex, 0, cell) < 0.001


def test_h3_boundary_distance_wraps_longitude(grid):
    adapter = H3TrackingGrid(grid, 13)
    cell = adapter.lat_lon_to_cell_index(0, 179.999999)
    depth = adapter._distance_to_cell_boundary(0, 179.999999, 0, cell)
    assert 0 <= depth < 10
    assert math.isclose(depth, adapter._distance_to_cell_boundary(0, -180.000001, 0, cell),
                        abs_tol=0.00001)
    assert segment_distance_m((1, 0), (2, 0)) == 1
    assert segment_distance_m((1, 1), (1, 1)) == math.sqrt(2)


def test_score_distinguishes_wrong_time_from_matching_dwell_totals():
    score = Score()
    score.add([1, 2, 1], [2, 1, 1], [(0, 0)] * 3, lambda cell: (0, cell / 111_320))
    assert score.to_dict()["dwell_error_fraction"] == 0
    assert score.to_dict()["wrong_cell_fraction"] == 1
    assert math.isclose(score.to_dict()["position_error_mean_m"], 1.5, abs_tol=0.00001)
