"""CLI smoke tests (run the real executable via subprocess)."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "quasi_hex_cli.py"), *args],
        capture_output=True, text=True, cwd=str(ROOT), timeout=120,
    )


def test_cli_version():
    proc = run_cli("--version")
    assert proc.returncode == 0
    assert "quasi-hex" in proc.stdout
    assert "dictionary v1" in proc.stdout


def test_cli_encode_json_is_clean():
    proc = run_cli("encode", "40.7128", "-74.0060", "--json")
    assert proc.returncode == 0
    # --json must produce ONLY JSON on stdout (no startup banner).
    data = json.loads(proc.stdout)
    assert data["name"]
    assert data["confidence"] >= 0


def test_cli_decode_roundtrip():
    encoded = json.loads(
        run_cli("encode", "40.7128", "-74.0060", "--json").stdout
    )
    proc = run_cli("decode", encoded["name"], "--json")
    assert proc.returncode == 0
    decoded = json.loads(proc.stdout)
    assert abs(decoded["lat"] - 40.7128) < 0.001
    assert abs(decoded["lon"] + 74.0060) < 0.001


def test_cli_decode_bad_name_exits_nonzero():
    proc = run_cli("decode", "zzzzzzzzzzzzzzzzzzzzzzzz", "--json")
    assert proc.returncode == 1
    assert "ERROR" in proc.stderr


def test_cli_info():
    proc = run_cli("info")
    assert proc.returncode == 0
    assert "Total cells:" in proc.stdout
    assert "dictionary v1" in proc.stdout
    assert "Legacy compact dictionary capacity: 6,801,760,964,123 combinations" in proc.stdout
    assert "Phrase address-space utilization: 100% (6,800,861,874,583 assigned)" in proc.stdout
    assert "Coverage:" not in proc.stdout


def test_cli_invalid_grid_setting_exits_cleanly():
    proc = run_cli("--cell-side", "0", "info")
    assert proc.returncode == 1
    assert "cell side must be finite and positive" in proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""


def test_dwell_cli_reports_time_by_phrase_address(tmp_path):
    csv_file = tmp_path / "track.csv"
    csv_file.write_text(
        "timestamp_s,lat,lon,accuracy_m\n0,40.7128,-74.006,2\n6,40.7128,-74.006,\n",
        encoding="utf-8",
    )
    result = run_cli("dwell", str(csv_file), "--json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["dwell_seconds"] == 6
    assert report["skipped_gap_seconds"] == 0
    assert report["cells"][0]["name"].count(" / ") == 2


def test_dwell_cli_accepts_known_stop_csv(tmp_path, grid):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(index)
    _, _, _, east = grid.cell_bounds(index)
    wrong_lon = east + (east - lon) / 10
    track_csv = tmp_path / "track.csv"
    track_csv.write_text("timestamp_s,lat,lon,accuracy_m\n"
                         + "".join(f"{t},{lat},{wrong_lon},4\n" for t in range(8)), encoding="utf-8")
    anchor_csv = tmp_path / "anchors.csv"
    anchor_csv.write_text(f"lat,lon\n{lat},{lon}\n", encoding="utf-8")

    result = run_cli("dwell", str(track_csv), "--stop-anchors", str(anchor_csv), "--json")

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["anchored_seconds"] == 7
    assert report["cells"][0]["cell_index"] == index
