"""
Command-line interface for the Quasi-Hex Global Namer.

Usage:
  python quasi_hex_cli.py encode 40.7128 -74.0060 --accuracy 5
  python quasi_hex_cli.py decode clamrotoparthashbubblevo
  python quasi_hex_cli.py info
  python quasi_hex_cli.py dwell track.csv --json
  python quasi_hex_cli.py encode 40.7128 -74.0060 --json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import asdict
from pathlib import Path

from quasi_hex_dwell import DEFAULT_MAX_GAP_SECONDS, GPSFix, StopAnchor, dwell_by_cell
from quasi_hex_grid import (
    DICT_VERSION,
    QuasiHexGrid,
    __version__,
    load_config_defaults,
)

APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config.yaml"


def build_grid(args, verbose: bool = True) -> QuasiHexGrid:
    """Create the grid from config.yaml, then apply CLI overrides."""
    settings = load_config_defaults(str(CONFIG_FILE))
    if args.cell_side is not None:
        settings["cell_side_meters"] = args.cell_side
    if args.parts is not None:
        settings["parts_per_name"] = args.parts
    if args.hysteresis is not None:
        settings["hysteresis_meters"] = args.hysteresis
    if args.db is not None:
        settings["db_path"] = str(args.db)
    return QuasiHexGrid(verbose=verbose, **settings)


def load_parts(grid: QuasiHexGrid):
    parts = grid.load_name_parts()
    if not parts:
        print("ERROR: No name parts found. Run generate_names.py first.", file=sys.stderr)
        sys.exit(1)
    return parts


def cmd_encode(args):
    grid = build_grid(args, verbose=not args.json)
    parts = load_parts(grid)

    try:
        result = grid.lat_lon_to_name_with_confidence(
            args.lat, args.lon, accuracy_m=args.accuracy, parts=parts
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    name = grid.cell_index_to_address(result.cell_index)
    if args.json:
        print(json.dumps({
            "lat": args.lat,
            "lon": args.lon,
            **result.to_dict(),
            "name": name,
            "compact_name": result.name,
            "legacy_phrase_name": grid.cell_index_to_phrase_name(result.cell_index),
            "address_version": "v2",
        }, indent=2))
    else:
        print(f"Name: {name}")
        print(f"Cell index: {result.cell_index:,}")
        print(f"Center: {result.lat:.6f}, {result.lon:.6f}")
        print(f"Confidence: {result.confidence:.1%}")
        print(f"Distance to boundary: {result.distance_to_boundary_m:.1f} m")
        print(f"GPS accuracy: ±{result.accuracy_m:.1f} m")
        print(f"Stable: {result.stable}")


def cmd_decode(args):
    grid = build_grid(args, verbose=not args.json)
    parts = load_parts(grid)

    try:
        index = grid.name_to_cell_index(args.name, parts)
        lat, lon = grid.cell_index_to_lat_lon(index)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    name = grid.cell_index_to_address(index)
    if args.json:
        print(json.dumps({
            "name": name,
            "compact_name": grid.cell_index_to_name(index, parts),
            "legacy_phrase_name": grid.cell_index_to_phrase_name(index),
            "address_version": "v2",
            "lat": lat,
            "lon": lon,
        }, indent=2))
    else:
        print(f"Name: {name}")
        print(f"Coordinates: {lat:.6f}, {lon:.6f}")


def cmd_info(args):
    grid = build_grid(args, verbose=False)
    parts = load_parts(grid)

    print(f"Quasi-Hex Namer v{__version__} (dictionary {DICT_VERSION})")
    print(f"Cell side: {grid.cell_side} m")
    print(f"Cell area: {grid.cell_area:.2f} m²")
    print(f"Total cells: {grid.total_cells:,}")
    print(f"Legacy compact dictionary entries: {len(parts):,}")
    legacy_capacity = len(parts) ** grid.parts_per_name
    print(f"Legacy compact dictionary capacity: {legacy_capacity:,} combinations")
    phrase_capacity = math.prod(grid.phrase_names.radices)
    phrase_usage = f"{grid.total_cells:,} of {phrase_capacity:,} assigned"
    if grid.total_cells == phrase_capacity:
        phrase_usage = f"100% ({grid.total_cells:,} assigned)"
    print(f"Phrase bank combinations: {phrase_capacity:,}")
    print(f"Phrase address-space utilization: {phrase_usage}")
    print("Compound v2 vocabulary: 18,947 tokens")
    print(f"Compound v2 capacity: {grid.compound_names.capacity:,} combinations")
    print(f"Compound v2 utilization: {grid.total_cells / grid.compound_names.capacity:.5%}")
    print(f"Hysteresis: {grid.hysteresis_meters} m")


def read_gps_csv(stream):
    reader = csv.DictReader(stream, strict=True)
    required = {"timestamp_s", "lat", "lon"}
    columns = reader.fieldnames or []
    if not required.issubset(columns) or len(set(columns)) != len(columns):
        raise ValueError("GPS CSV needs unique timestamp_s, lat and lon columns")
    for row in reader:
        try:
            if None in row or any(row[key] is None for key in required):
                raise ValueError
            accuracy = row.get("accuracy_m")
            yield GPSFix(
                float(row["timestamp_s"]), float(row["lat"]), float(row["lon"]),
                float(accuracy) if accuracy and accuracy.strip() else 5.0,
            )
        except ValueError as exc:
            raise ValueError(f"CSV line {reader.line_num}: expected numeric GPS fields") from exc


def cmd_dwell(args):
    grid = build_grid(args, verbose=False)
    try:
        anchors = []
        if args.stop_anchors is not None:
            with args.stop_anchors.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream, strict=True)
                if not {"lat", "lon"}.issubset(reader.fieldnames or []):
                    raise ValueError("stop-anchor CSV needs lat and lon columns")
                for row in reader:
                    try:
                        anchors.append(StopAnchor(float(row["lat"]), float(row["lon"])))
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"stop-anchor CSV line {reader.line_num}: expected numeric coordinates") from exc
        with args.csv_file.open(encoding="utf-8-sig", newline="") as stream:
            report = dwell_by_cell(grid, read_gps_csv(stream), max_gap_seconds=args.max_gap_seconds,
                                   stop_anchors=anchors, calibrate_bias=args.calibrate_stop_bias)
    except (OSError, csv.Error) as exc:
        raise ValueError(f"cannot read GPS CSV: {exc}") from exc

    if args.json:
        print(json.dumps(asdict(report), indent=2))
        return
    print(f"Dwell: {report.dwell_seconds:.3f} s across {len(report.cells)} cells "
          f"({report.uncertain_seconds:.3f} s uncertain)")
    print(f"Time classified as moving: {report.moving_seconds:.3f} s")
    print(f"Uncertain stopped time: {report.uncertain_stopped_seconds:.3f} s")
    print(f"Quiet stop recoveries: {report.stop_recoveries}")
    if args.calibrate_stop_bias:
        print(f"Time using stop-calibrated GPS: {report.bias_corrected_seconds:.3f} s")
    if args.stop_anchors is not None:
        print(f"Dwell matched to known stops: {report.anchored_seconds:.3f} s")
    print(f"Transitions: {report.transitions} ({report.uncertain_transitions} uncertain)")
    print(f"Time skipped across gaps: {report.skipped_gap_seconds:.3f} s")
    for cell in report.cells:
        print(f"{cell.dwell_seconds:.3f} s | {cell.uncertain_seconds:.3f} s uncertain | {cell.name}")


def main():
    parser = argparse.ArgumentParser(
        description="Quasi-Hex Global Namer CLI"
    )
    parser.add_argument(
        "--version", action="version",
        version=f"quasi-hex {__version__} (dictionary {DICT_VERSION})",
    )
    parser.add_argument(
        "--cell-side", type=float, default=None, dest="cell_side",
        help="Grid side parameter in meters (default: from config.yaml)",
    )
    parser.add_argument(
        "--parts", type=int, default=None,
        help="Number of name parts per encoded name (default: from config.yaml)",
    )
    parser.add_argument(
        "--hysteresis", type=float, default=None,
        help="Hysteresis buffer in meters (default: from config.yaml)",
    )
    parser.add_argument(
        "--db", type=Path, default=None,
        help="Path to the name-parts SQLite database (default: alongside this script)",
    )

    # --json lives on the subparsers so it can be used after the
    # subcommand (e.g. `encode 40.7 -74.0 --json`).
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json", action="store_true",
        help="Output machine-readable JSON (suppresses the startup banner)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # encode
    enc = subparsers.add_parser("encode", parents=[common],
                                help="Encode lat/lon to a name")
    enc.add_argument("lat", type=float, help="Latitude")
    enc.add_argument("lon", type=float, help="Longitude")
    enc.add_argument(
        "--accuracy", type=float, default=5.0,
        help="GPS accuracy in meters (default: 5.0)",
    )
    enc.set_defaults(func=cmd_encode)

    # decode
    dec = subparsers.add_parser("decode", parents=[common],
                                help="Decode a name to lat/lon")
    dec.add_argument("name", type=str, help="quoted phrase address or legacy compact name")
    dec.set_defaults(func=cmd_decode)

    # info
    info = subparsers.add_parser("info", parents=[common],
                                 help="Show grid statistics")
    info.set_defaults(func=cmd_info)

    dwell = subparsers.add_parser("dwell", parents=[common], help="Summarize GPS dwell time by cell")
    dwell.add_argument("csv_file", type=Path, help="CSV with timestamp_s, lat, lon and optional accuracy_m")
    dwell.add_argument(
        "--max-gap-seconds", type=float, default=DEFAULT_MAX_GAP_SECONDS,
        help="Skip intervals longer than this many seconds (default: %(default)s)",
    )
    dwell.add_argument("--stop-anchors", type=Path, help="Optional CSV of known stop lat/lon coordinates")
    dwell.add_argument("--calibrate-stop-bias", action="store_true",
                       help="Opt in to a 60-second GPS offset correction from independent stop anchors")
    dwell.set_defaults(func=cmd_dwell)

    args = parser.parse_args()
    try:
        args.func(args)
    except ValueError as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
