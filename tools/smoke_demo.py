"""Check a running container or hosted demo using public sample coordinates."""

import argparse
import json
import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def check_demo(base_url, wait_seconds=90):
    base_url = base_url.rstrip("/")

    def request(path, expected=200, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = Request(base_url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as response:
                status, payload = response.status, response.read()
        except HTTPError as exc:
            status, payload = exc.code, exc.read()
        if status != expected:
            raise AssertionError(f"{path}: expected HTTP {expected}, got {status}")
        return payload

    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            health = json.loads(request("/api/health"))
            assert health["status"] == "ok"
            assert health["phrase_combinations"] == 6_800_861_874_583
            break
        except (OSError, HTTPException, AssertionError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)

    assert b"Quasi-Hex Namer" in request("/")
    assert b"Address Grid" in request("/hex-view")
    for path in ("/static/map-grid.js", "/manifest.json", "/service-worker.js"):
        assert request(path)
    encoded = json.loads(request("/api/name?lat=40.7128&lon=-74.006&accuracy=5"))
    assert encoded["legacy_phrase_name"] == "fishing walrus / merrily jumping halibut / steadily applauding boulder"
    assert encoded["address_version"] == "v2"
    assert len(encoded["name"].split(".")) == 3
    legacy = json.loads(request("/api/lookup?" + urlencode({"name": encoded["legacy_phrase_name"]})))
    assert legacy["cell_index"] == encoded["cell_index"]
    lookup = json.loads(request("/api/lookup?" + urlencode({"name": encoded["name"]})))
    assert lookup["cell_index"] == encoded["cell_index"]
    assert lookup["cell_bounds"] == encoded["cell_bounds"]
    bounds = dict(zip(("south", "west", "north", "east"), encoded["cell_bounds"], strict=True))
    viewport = json.loads(request("/api/grid?" + urlencode(bounds)))
    assert viewport == {"cells": [encoded["cell_bounds"]], "truncated": False}
    for query in ("lat=nan&lon=0", "lat=91&lon=0", "lat=0&lon=0&accuracy=-1"):
        assert "error" in json.loads(request("/api/name?" + query, expected=400))
    batch = json.loads(request("/api/batch", body={"points": [
        {"lat": 40.7128, "lon": -74.006}, {"lat": "invalid", "lon": 0},
    ]}))
    assert batch["results"][0]["name"] == encoded["name"]
    assert "error" in batch["results"][1]
    disabled = json.loads(request("/api/place?lat=40.7128&lon=-74.006", expected=404))
    assert disabled["error"] == "reverse geocoding is disabled"
    print(f"Demo smoke checks passed: {base_url}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--wait-seconds", type=float, default=90)
    args = parser.parse_args()
    check_demo(args.base_url, args.wait_seconds)
