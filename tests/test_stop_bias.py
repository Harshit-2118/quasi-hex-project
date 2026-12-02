"""Stop recovery and independent-anchor calibration must preserve causality."""

import json

import pytest

from quasi_hex_dwell import (
    AssignedFix,
    GPSFix,
    StopAnchor,
    assign_fixes,
    calibrate_stop_bias,
    dwell_by_cell,
)


def test_quiet_precise_fixes_release_an_initial_wrong_cell(grid):
    cell = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(cell)
    east = grid.cell_bounds(cell)[3]
    scale = grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(0, lat, east + 0.2 / scale, 0.2)] + [
        GPSFix(t, lat, east - 1.0 / scale, 0.2) for t in range(1, 10)
    ]
    old = list(assign_fixes(grid, fixes, refine_stops=False))
    new = list(assign_fixes(grid, fixes))
    assert all(f.cell_index != cell for f in old)
    assert new[6].cell_index != cell
    assert new[7].cell_index == cell and new[7].stop_recovered
    assert dwell_by_cell(grid, fixes).stop_recoveries == 1


def test_ambiguous_stationary_bias_is_not_invented_away(grid):
    cell = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(cell)
    east = grid.cell_bounds(cell)[3]
    observed = east + 0.2 / grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(t, lat, observed, 4) for t in range(12)]
    report = dwell_by_cell(grid, fixes)
    assert report.cells[0].cell_index != cell
    assert report.uncertain_stopped_seconds == report.dwell_seconds == 11
    assert report.stop_recoveries == 0
    known = dwell_by_cell(grid, fixes, stop_anchors=[StopAnchor(lat, lon)], calibrate_bias=True)
    assert known.cells[0].cell_index == cell
    assert known.uncertain_stopped_seconds == 0
    assert known.bias_corrected_seconds > 0


def calibration_track(grid):
    lat, lon = grid.cell_index_to_lat_lon(grid.lat_lon_to_cell_index(40.7128, -74.006))
    step = 1 / grid._meters_per_degree_lon(lat)
    fixes = [GPSFix(t, lat, lon + (4 + max(t - 10, 0)) * step, 4) for t in range(31)]
    return fixes, StopAnchor(lat, lon), step


def test_stop_bias_is_causal_and_preserves_reported_accuracy(grid):
    fixes, anchor, step = calibration_track(grid)
    assigned = list(assign_fixes(grid, fixes))
    corrected, indexes = calibrate_stop_bias(grid, fixes, assigned, [anchor])
    assert not indexes.intersection(range(6))
    assert 6 in indexes and 20 in indexes
    assert corrected[20].lon == pytest.approx(fixes[20].lon - 4 * step)
    assert [p.accuracy_m for p in corrected] == [p.accuracy_m for p in fixes]
    prefix, prefix_indexes = calibrate_stop_bias(grid, fixes[:15], assigned[:15], [anchor])
    assert corrected[:15] == prefix
    assert {i for i in indexes if i < 15} == prefix_indexes


@pytest.mark.parametrize("reset", ["expiry", "gap", "teleport"])
def test_bias_does_not_survive_expiry_gap_or_repositioning(grid, reset):
    fixes, anchor, _ = calibration_track(grid)
    fixes = fixes[:7]
    assignments = [AssignedFix(0, False, 0 if i == 0 else 1, False) for i in range(7)]
    last = fixes[-1]
    timestamp = 67 if reset == "expiry" else 8
    latitude = last.lat + (0.01 if reset == "teleport" else 0)
    fixes.append(GPSFix(timestamp, latitude, last.lon, 4))
    assignments.append(AssignedFix(0, False, timestamp - last.timestamp_s,
                                   reset == "gap", moving=True))
    corrected, indexes = calibrate_stop_bias(grid, fixes, assignments, [anchor])
    assert 6 in indexes
    assert 7 not in indexes
    assert corrected[-1] == fixes[-1]


def test_calibration_requires_a_unique_known_stop(grid):
    fixes, anchor, step = calibration_track(grid)
    assigned = list(assign_fixes(grid, fixes))
    with pytest.raises(ValueError, match="requires independent stop anchors"):
        calibrate_stop_bias(grid, fixes, assigned, [])
    with pytest.raises(ValueError, match="requires independent stop anchors"):
        dwell_by_cell(grid, fixes, calibrate_bias=True)
    with pytest.raises(ValueError, match="maximum age"):
        calibrate_stop_bias(grid, fixes, assigned, [anchor], max_age_seconds=float("nan"))
    unchanged, indexes = calibrate_stop_bias(
        grid, fixes, assigned, [anchor, StopAnchor(anchor.lat, anchor.lon + step)],
    )
    assert unchanged == tuple(fixes) and not indexes


def test_h3_and_quasi_receive_identical_calibration(grid):
    pytest.importorskip("h3")
    from tools.h3_tracking import H3TrackingGrid

    fixes, anchor, _ = calibration_track(grid)
    expected = calibrate_stop_bias(grid, fixes, list(assign_fixes(grid, fixes)), [anchor])
    for resolution in (12, 13):
        adapter = H3TrackingGrid(grid, resolution)
        assert calibrate_stop_bias(adapter, fixes, list(assign_fixes(adapter, fixes)), [anchor]) == expected


def test_cli_exposes_calibration_and_reports_provenance(tmp_path, grid, monkeypatch, capsys):
    from quasi_hex_cli import main

    fixes, anchor, _ = calibration_track(grid)
    track = tmp_path / "track.csv"
    track.write_text("timestamp_s,lat,lon,accuracy_m\n" + "".join(
        f"{f.timestamp_s},{f.lat},{f.lon},{f.accuracy_m}\n" for f in fixes
    ))
    stops = tmp_path / "stops.csv"
    stops.write_text(f"lat,lon\n{anchor.lat},{anchor.lon}\n")
    monkeypatch.setattr("sys.argv", ["quasi_hex_cli", "dwell", str(track), "--stop-anchors",
                                    str(stops), "--calibrate-stop-bias", "--json"])
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["dwell_seconds"] == 30
    assert report["bias_corrected_seconds"] > 0
    assert "uncertain_stopped_seconds" in report


def test_cli_rejects_calibration_without_known_anchors(tmp_path, monkeypatch, capsys):
    from quasi_hex_cli import main

    track = tmp_path / "track.csv"
    track.write_text("timestamp_s,lat,lon\n0,0,0\n")
    monkeypatch.setattr("sys.argv", ["quasi_hex_cli", "dwell", str(track), "--calibrate-stop-bias"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert "requires independent stop anchors" in capsys.readouterr().err
