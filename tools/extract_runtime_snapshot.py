"""Extract a startup snapshot for QuantumSafe CLI import, without exposing other log lines."""

import argparse
import json
from pathlib import Path

PREFIX = "QUANTUMSAFE_RUNTIME "


def extract_snapshot(log_text):
    for line in reversed(log_text.splitlines()):
        if PREFIX not in line:
            continue
        try:
            record = json.loads(line.partition(PREFIX)[2])
            snapshot = record["snapshot"]
            if record["schemaVersion"] != "1.0" or snapshot["schemaVersion"] != "1.0":
                raise ValueError("Unsupported runtime record version")
            return snapshot
        except (ValueError, KeyError, TypeError):
            raise ValueError("Latest runtime record is incomplete or unsupported; inspect deployment association") from None
    raise ValueError("No complete runtime snapshot found; no observation can be inferred")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    snapshot = extract_snapshot(args.logs.read_text(encoding="utf8"))
    with args.output.open("x", encoding="utf8") as destination:
        destination.write(json.dumps(snapshot, indent=2) + "\n")
    print("Snapshot extracted. Validate it against QuantumSafe's snapshot contract before import.")
