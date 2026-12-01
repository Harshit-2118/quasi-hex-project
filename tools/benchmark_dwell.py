"""Compare Quasi-Hex and H3 dwell accuracy on identical synthetic GPS traces."""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path

from quasi_hex_dwell import GPSFix, assign_fixes
from quasi_hex_grid import QuasiHexGrid

SITES = ((40.7128, -74.006), (51.5074, -0.1278), (12.9716, 77.5946))
ACCURACIES_M = (1.5, 3.0, 6.0, 10.0)
SCENARIOS = ("stationary", "stop-and-go", "walking")
SECONDS = 120
MATCH_WINDOW_SECONDS = 2


def motion(scenario, second):
    if scenario == "stationary":
        return 0.0, 0.0
    if scenario == "stop-and-go":
        return 1.2 * min(max(second - 25, 0), 30), 1.1 * min(max(second - 80, 0), 20)
    return 1.05 * second, 0.35 * second + 2 * math.sin(second / 8)


def traces(seed):
    rng = random.Random(seed)
    for scenario in SCENARIOS:
        for base_lat, base_lon in SITES:
            lon_scale = 111_320 * math.cos(math.radians(base_lat))
            for accuracy in ACCURACIES_M:
                # Pick the offset before examining either grid's cell assignment.
                anchor_east, anchor_north = rng.uniform(-60, 60), rng.uniform(-60, 60)
                sigma = accuracy / 1.51  # about a 68% radius for isotropic Gaussian errors
                correlation = 0.55
                innovation = sigma * math.sqrt(1 - correlation ** 2)
                error_east, error_north = rng.gauss(0, sigma), rng.gauss(0, sigma)
                truth, noisy = [], []
                for second in range(SECONDS + 1):
                    east, north = motion(scenario, second)
                    lat = base_lat + (anchor_north + north) / 111_320
                    lon = base_lon + (anchor_east + east) / lon_scale
                    truth.append((lat, lon))
                    noisy.append(GPSFix(second, lat + error_north / 111_320,
                                        lon + error_east / lon_scale, accuracy))
                    error_east = correlation * error_east + rng.gauss(0, innovation)
                    error_north = correlation * error_north + rng.gauss(0, innovation)
                yield scenario, truth, noisy


def confirmed_track(cells):
    """Confirm a new H3 cell after two consecutive fixes in that cell."""
    current = previous = cells[0]
    yield current
    for cell in cells[1:]:
        if cell == previous:
            current = cell
        yield current
        previous = cell


def switches(cells):
    for second, (before, after) in enumerate(zip(cells, cells[1:], strict=False), start=1):
        if before != after:
            yield second, (before, after)


@dataclass
class Score:
    seconds: int = 0
    dwell_error_seconds: float = 0.0
    false_switches: int = 0
    missed_switches: int = 0
    true_switches: int = 0

    def add(self, truth, observed):
        if len(truth) != len(observed):
            raise ValueError("truth and observed tracks must have the same length")
        # All benchmark traces use one-second fixes and the same left-hold rule as the CLI.
        self.seconds += len(truth) - 1
        expected_dwell, actual_dwell = Counter(truth[:-1]), Counter(observed[:-1])
        self.dwell_error_seconds += (sum((expected_dwell - actual_dwell).values())
                                     + sum((actual_dwell - expected_dwell).values())) / 2

        expected_events = defaultdict(deque)
        expected_count = 0
        for second, edge in switches(truth):
            expected_events[edge].append(second)
            expected_count += 1
        observed_count = matched = 0
        for second, edge in switches(observed):
            observed_count += 1
            candidates = expected_events[edge]
            while candidates and candidates[0] < second - MATCH_WINDOW_SECONDS:
                candidates.popleft()
            if candidates and candidates[0] <= second + MATCH_WINDOW_SECONDS:
                candidates.popleft()
                matched += 1
        self.true_switches += expected_count
        self.false_switches += observed_count - matched
        self.missed_switches += expected_count - matched

    def to_dict(self):
        return {**asdict(self), "dwell_error_fraction": self.dwell_error_seconds / self.seconds}


def run(seed, h3):
    config = Path(__file__).resolve().parents[1] / "config.yaml"
    grid = QuasiHexGrid.from_config(str(config), verbose=False)
    scores = {scenario: defaultdict(Score) for scenario in (*SCENARIOS, "all")}
    for scenario, clean, fixes in traces(seed):
        observed = [(fix.lat, fix.lon) for fix in fixes]
        quasi_truth = [grid.lat_lon_to_cell_index(*point) for point in clean]
        candidates = {
            "Quasi-Hex direct": (quasi_truth, [grid.lat_lon_to_cell_index(*p) for p in observed]),
            "Quasi-Hex fixed": (quasi_truth, [fix.cell_index for fix in assign_fixes(
                grid, fixes, adaptive=False,
            )]),
            "Quasi-Hex adaptive": (quasi_truth, [fix.cell_index for fix in assign_fixes(grid, fixes)]),
        }
        for resolution in (12, 13):
            h3_truth = [h3.latlng_to_cell(*point, resolution) for point in clean]
            h3_observed = [h3.latlng_to_cell(*point, resolution) for point in observed]
            candidates[f"H3 r{resolution} direct"] = h3_truth, h3_observed
            if resolution == 13:
                candidates["H3 r13 two-fix"] = h3_truth, list(confirmed_track(h3_observed))
        for method, (truth, estimate) in candidates.items():
            scores[scenario][method].add(truth, estimate)
            scores["all"][method].add(truth, estimate)
    return {
        "seed": seed,
        "h3_versions": h3.versions(),
        "traces": len(SCENARIOS) * len(SITES) * len(ACCURACIES_M),
        "results": [{"scenario": scenario, "method": method, **score.to_dict()}
                    for scenario, methods in scores.items() for method, score in methods.items()],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--json", action="store_true", help="Print full machine-readable scores")
    args = parser.parse_args()
    try:
        import h3
    except ModuleNotFoundError as exc:
        if exc.name != "h3":
            raise
        parser.exit(1, "Install the benchmark extras with pip install -r requirements-benchmark.txt\n")
    report = run(args.seed, h3)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    print(f"Seed {report['seed']} | {report['traces']} synthetic traces | H3 {report['h3_versions']}")
    print(f"{'Scenario':<13} {'Method':<18} {'Dwell error':>11} {'False':>8} {'Missed':>8} {'True':>8}")
    for row in report["results"]:
        print(f"{row['scenario']:<13} {row['method']:<18} {row['dwell_error_fraction']:>11.2%} "
              f"{row['false_switches']:>8} {row['missed_switches']:>8} {row['true_switches']:>8}")


if __name__ == "__main__":
    main()
