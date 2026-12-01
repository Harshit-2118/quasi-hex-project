import pytest

from quasi_hex_dwell import GPSFix, StopAnchor, assign_fixes, dwell_by_cell
from tools.benchmark_dwell import Score, confirmed_track


def test_dwell_holds_edge_jitter_and_counts_a_confirmed_move(grid):
    start = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(start)
    _, _, _, east = grid.cell_bounds(start)
    near = (east - lon) / 10
    inside = (east - lon) * 0.75
    fixes = [GPSFix(t, lat, point, 1.0) for t, point in enumerate(
        (lon, east - near, east + near, east + inside, east + inside),
    )]

    report = dwell_by_cell(grid, fixes)

    assert report.fixes == 5
    assert report.dwell_seconds == 4
    assert report.uncertain_seconds == 2
    assert report.transitions == report.uncertain_transitions == 1
    assert [cell.dwell_seconds for cell in report.cells] == [3, 1]
    assert all(grid.name_to_cell_index(cell.name) == cell.cell_index for cell in report.cells)


def test_dwell_skips_long_gaps_and_resets_the_tracker(grid):
    start = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(start)
    _, _, _, east = grid.cell_bounds(start)
    across = east + (east - lon) / 10
    fixes = [GPSFix(t, lat, point, 1.0) for t, point in
             ((0, lon), (5, lon), (95, across), (102, across))]

    report = dwell_by_cell(grid, fixes, max_gap_seconds=7)

    assert report.skipped_gap_seconds == 90
    assert report.dwell_seconds == 12
    assert report.transitions == 0
    assert [cell.dwell_seconds for cell in report.cells] == [7, 5]
    assert report.cells[0].cell_index == grid.lat_lon_to_cell_index(lat, across) != start


@pytest.mark.parametrize("timestamps", [(1, 1), (2, 1), (1, float("nan"))])
def test_invalid_timestamps_raise(grid, timestamps):
    with pytest.raises(ValueError, match="fix 2: timestamp"):
        dwell_by_cell(grid, [GPSFix(t, 40.7128, -74.006) for t in timestamps])


def test_single_fix_has_no_inferred_duration(grid):
    report = dwell_by_cell(grid, [GPSFix(0, 40.7128, -74.006)])
    assert report.fixes == 1
    assert report.dwell_seconds == 0
    assert report.cells == ()


def test_adaptive_tracking_holds_stationary_jitter(grid):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(index)
    _, _, _, east = grid.cell_bounds(index)
    wobble = (east - lon) / 10
    fixes = [GPSFix(0, lat, lon, 3)] + [
        GPSFix(second, lat, east + (-1) ** second * wobble, 3) for second in range(1, 41)
    ]

    assigned = list(assign_fixes(grid, fixes))

    assert {fix.cell_index for fix in assigned} == {index}
    assert not any(fix.moving for fix in assigned)
    assert dwell_by_cell(grid, fixes).moving_seconds == 0


def test_adaptive_tracking_follows_walking_and_rearms_when_stopped(grid):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(index)
    step = 1.1 / grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(second, lat, lon + min(second, 30) * step, 3) for second in range(61)]
    direct = [grid.lat_lon_to_cell_index(fix.lat, fix.lon) for fix in fixes]
    fixed = list(assign_fixes(grid, fixes, adaptive=False))
    adaptive = list(assign_fixes(grid, fixes))

    assert any(fix.moving for fix in adaptive[10:31])
    assert not adaptive[-1].moving
    adaptive_matches = sum(i == fix.cell_index for i, fix in zip(direct[10:31], adaptive[10:31], strict=True))
    fixed_matches = sum(i == fix.cell_index for i, fix in zip(direct[10:31], fixed[10:31], strict=True))
    assert adaptive_matches > fixed_matches
    assert dwell_by_cell(grid, fixes).moving_seconds > 0


def test_gap_resets_detected_movement(grid):
    lat, lon = 40.7128, -74.006
    step = 1.2 / grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(second, lat, lon + second * step, 2) for second in range(21)]
    fixes.append(GPSFix(60, lat, lon, 2))
    assigned = list(assign_fixes(grid, fixes))
    assert assigned[-2].moving
    assert assigned[-1].after_gap and not assigned[-1].moving


def test_antimeridian_does_not_look_like_a_large_move(grid):
    fixes = [GPSFix(t, 0, (-1) ** t * 179.999999, 1) for t in range(15)]
    assert not any(fix.moving for fix in assign_fixes(grid, fixes))


def test_known_stop_corrects_consistently_biased_gps(grid):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(index)
    _, _, _, east = grid.cell_bounds(index)
    observed = east + (east - lon) / 10
    fixes = [GPSFix(t, lat, observed, 4) for t in range(12)]

    gps_only = dwell_by_cell(grid, fixes)
    known_stop = dwell_by_cell(grid, fixes, stop_anchors=[StopAnchor(lat, lon)])

    assert gps_only.cells[0].cell_index != index
    assert known_stop.cells[0].cell_index == index
    assert gps_only.dwell_seconds == known_stop.dwell_seconds == known_stop.anchored_seconds == 11


def test_anchor_does_not_change_walking_assignments(grid):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(index)
    step = 1.2 / grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(t, lat, lon + (t - 15) * step, 4) for t in range(31)]

    assert dwell_by_cell(grid, fixes, stop_anchors=[StopAnchor(lat, lon)]) == dwell_by_cell(grid, fixes)


def test_anchor_match_requires_unique_location_and_continuous_evidence(grid):
    lat, lon = 40.7128, -74.006
    anchors = [StopAnchor(lat, lon), StopAnchor(lat + 0.000004, lon)]
    fixes = [GPSFix(t, lat, lon, 3) for t in range(12)]
    assert dwell_by_cell(grid, fixes, stop_anchors=anchors).anchored_seconds == 0

    sparse = [GPSFix(t, lat, lon, 3) for t in (0, 2, 4, 40, 42, 44)]
    assert dwell_by_cell(grid, sparse, stop_anchors=anchors[:1]).anchored_seconds == 0


def test_benchmark_matches_transitions_by_directed_pair_and_time():
    score = Score()
    score.add(list("AABBB"), list("ABABB"))
    score.add(list("AAA"), list("ABB"))
    assert score.seconds == 6
    assert score.dwell_error_seconds == 1
    assert score.true_switches == 1
    assert score.missed_switches == 0
    assert score.false_switches == 3
    assert list(confirmed_track(list("ABBABA"))) == list("AABBBB")
