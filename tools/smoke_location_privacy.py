"""Verify location POST compatibility and no-store over real HTTP (synthetic inputs)."""

import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def check_privacy(base_url):
    base_url = base_url.rstrip("/")
    checks = []

    def request(path, values=None, expected=200, *, form=False, method=None):
        data = None
        headers = {}
        if values is not None:
            data = (urlencode(values) if form else json.dumps(values)).encode()
            headers["Content-Type"] = (
                "application/x-www-form-urlencoded" if form else "application/json"
            )
        req = Request(base_url + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(req, timeout=15)
        except HTTPError as exc:
            response = exc
        with response:
            assert response.code == expected, (path, response.code, expected)
            assert response.headers.get("Cache-Control") == "no-store", path
            checks.append({"path": path.split("?")[0], "method": req.get_method(),
                           "status": response.code, "cacheControl": "no-store"})
            return response.read(), response.headers

    encoded, _ = request("/api/name", {"lat": 0, "lon": 0})
    encoded = json.loads(encoded)
    legacy, _ = request("/api/name?lat=0&lon=0")
    assert json.loads(legacy) == encoded
    lookup, _ = request("/api/lookup", {"name": encoded["name"]})
    assert json.loads(lookup)["cell_index"] == encoded["cell_index"]
    bounds = dict(zip(("south", "west", "north", "east"), encoded["cell_bounds"], strict=True))
    grid, _ = request("/api/grid", bounds)
    assert json.loads(grid)["cells"] == [encoded["cell_bounds"]]
    geojson, _ = request("/api/export/geojson", bounds)
    assert json.loads(geojson)["count"] == 1
    csv, headers = request("/api/export/csv", bounds)
    assert csv.decode().splitlines()[0] == "name,cell_index,lat,lon"
    assert "attachment" in headers["Content-Disposition"]
    batch, _ = request("/api/batch", {"points": [{"lat": 0, "lon": 0}]})
    assert json.loads(batch)["results"][0]["name"] == encoded["name"]
    request("/api/place", {"lat": 0, "lon": 0}, expected=404)
    request("/api/name", {"lat": 999, "lon": 0}, expected=400)
    request("/api/lookup", {"name": []}, expected=400)
    request("/api/not-a-route", expected=404)
    request("/api/name", method="PUT", expected=405)
    request("/api/health")
    page, _ = request("/")
    assert b"location-privacy.js" in page
    detailed, _ = request("/hex-view", {"lat": 0, "lon": 0, "zoom": 18}, form=True)
    assert b"Address Grid" in detailed
    request("/hexagon_view.html", {"lat": 0, "lon": 0, "zoom": 18}, form=True)
    request("/hex-view", {"lat": 999, "lon": 0}, expected=400, form=True)
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    args = parser.parse_args()
    results = check_privacy(args.base_url)
    print(f"Location privacy smoke passed: {len(results)} HTTP checks")
