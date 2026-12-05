"""
Flask web app + JSON API for the Quasi-Hex global naming system.

Endpoints
---------
  GET  /                         interactive Leaflet map
  GET  /hex-view                 detailed map with address cell boundaries
  GET  /api/name?lat=..&lon=..   encode coordinates to a three-phrase name (+confidence)
  GET  /api/lookup?name=...      decode a name to coordinates
  POST /api/batch                batch encode multiple coordinates
  GET  /api/grid                 address cell boundaries in the viewport
  GET  /api/export/geojson       export visible cells as GeoJSON
  GET  /api/export/csv           export visible cells as CSV
  GET  /api/place?lat=..&lon=..  optional reverse geocoding (disabled by default)
  GET  /api/health               service health + build info
  GET  /manifest.json            PWA manifest
  GET  /service-worker.js        PWA service worker

Run:
  pip install -r requirements.txt
  python app.py            # development server
  # or: gunicorn --bind 0.0.0.0:5000 app:app   (production, see Dockerfile)
"""

from __future__ import annotations

import json
import math
import urllib.request
from contextlib import closing
from functools import lru_cache
from itertools import islice
from pathlib import Path

import yaml
from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from compound_names import ADDRESS_VERSION, VOCABULARY_SIZE
from phrase_names import PHRASE_VERSION
from quasi_hex_grid import DICT_VERSION, CellResult, QuasiHexGrid, __version__

APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config.yaml"

# --------------------------------------------------------------------- #
# Configuration & grid bootstrap
# --------------------------------------------------------------------- #
def load_config(path: Path = CONFIG_FILE) -> dict:
    try:
        with open(path) as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}


CONFIG = load_config()

grid = QuasiHexGrid.from_config(str(CONFIG_FILE), verbose=False)
NAME_PARTS = grid.load_name_parts()
if not NAME_PARTS:
    raise RuntimeError(
        "No name parts found. Run generate_names.py first to build the database."
    )

grid.dictionary_capacity(NAME_PARTS)

app = Flask(__name__)
app.json.sort_keys = False
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
app.config["REVERSE_GEOCODING_ENABLED"] = (
    CONFIG.get("reverse_geocoding", {}).get("enabled", False) is True
)


# --------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------- #
@app.after_request
def prevent_location_response_storage(response):
    """Cover successful responses and framework errors, including legacy GETs."""
    if request.path.startswith("/api/") or request.path in (
        "/", "/hex-view", "/hexagon_view.html",
    ):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


def _request_values():
    if request.method != "POST":
        return request.args
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("JSON object is required")
    return data


def result_payload(result: CellResult, lat: float | None = None, lon: float | None = None) -> dict:
    """CellResult -> JSON payload (shared by /api/name and /api/batch)."""
    payload = result.to_dict()
    payload["compact_name"] = result.name
    payload["legacy_phrase_name"] = grid.cell_index_to_phrase_name(result.cell_index)
    payload["address_version"] = ADDRESS_VERSION
    payload["name"] = grid.cell_index_to_address(result.cell_index)
    if lat is not None:
        payload["lat"] = lat
        payload["lon"] = lon
    return payload


def _number(value, label):
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number")
    return number


def _coordinates(values, default=None, *, wrap_longitude=False):
    lat = _number(values.get("lat", default), "lat")
    lon = _number(values.get("lon", default), "lon")
    if not -90 <= lat <= 90:
        raise ValueError("lat must be between -90 and 90")
    if not wrap_longitude and not -180 <= lon <= 180:
        raise ValueError("lon must be between -180 and 180")
    return lat, lon


def _encode(values):
    lat, lon = _coordinates(values, wrap_longitude=True)
    accuracy = _number(values.get("accuracy", 5.0), "accuracy")
    result = grid.lat_lon_to_name_with_confidence(lat, lon, accuracy, NAME_PARTS)
    return result_payload(result, lat, lon)


def _parse_bounds():
    values = _request_values()
    south, west, north, east = (
        _number(values.get(key), key) for key in ("south", "west", "north", "east")
    )
    if not -90 <= south < north <= 90:
        raise ValueError("bounds must satisfy -90 <= south < north <= 90")
    if not (-180 <= west <= 180 and -180 <= east <= 180) or west == east:
        raise ValueError("west and east must be distinct longitudes between -180 and 180")
    if west == 180 and east == -180:
        raise ValueError("bounds must span a nonzero longitude range")
    intervals = [(west, east)] if west < east else [(west, 180.0), (-180.0, east)]
    return south, north, [(left, right) for left, right in intervals if left < right]


MAX_EXPORT_FEATURES = 3000


def _viewport_cells(south, north, intervals, *, centers_only=False):
    seen = set()
    for west, east in intervals:
        for index, bounds in grid.cells_in_bounds(south, west, north, east):
            bottom, left, top, right = bounds
            lat, lon = (bottom + top) / 2.0, (left + right) / 2.0
            if centers_only and not (south <= lat <= north and west <= lon <= east):
                continue
            if index not in seen:
                seen.add(index)
                yield index, bounds, lat, lon


def _limited_viewport(centers_only=False):
    cells = _viewport_cells(*_parse_bounds(), centers_only=centers_only)
    chunk = list(islice(cells, MAX_EXPORT_FEATURES + 1))
    return chunk[:MAX_EXPORT_FEATURES], len(chunk) > MAX_EXPORT_FEATURES


@lru_cache(maxsize=256)
def reverse_geocode(lat: float, lon: float) -> dict:
    """Look up a human-readable place name via Nominatim (cached, best effort)."""
    url = (
        "https://nominatim.openstreetmap.org/reverse"
        f"?lat={lat}&lon={lon}&format=json&zoom=10&accept-language=en"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "quasi-hex-namer/1.0"})
        with closing(urllib.request.urlopen(req, timeout=5)) as resp:
            data = json.loads(resp.read().decode())
        address = data.get("address", {})
        parts = [address[k] for k in ("suburb", "city", "town", "village",
                                      "county", "state", "country") if k in address]
        return {
            "display_name": data.get("display_name", ""),
            "place": ", ".join(parts) if parts else data.get("display_name", ""),
        }
    except Exception:
        return {"display_name": "", "place": ""}


# --------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------- #
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/hex-view", methods=["GET", "POST"])
@app.route("/hexagon_view.html", methods=["GET", "POST"])  # legacy alias
def hexagon_view():
    try:
        values = request.form if request.method == "POST" else request.args
        lat, lon = _coordinates(values, default=0)
        zoom = int(values.get("zoom", 18))
        # Accept the legacy parameter for existing links.
        _number(values.get("buffer_km", 2), "buffer_km")
    except (TypeError, ValueError):
        return "Invalid map parameters. Use finite coordinates, an integer zoom and a finite buffer.", 400

    min_zoom, max_zoom = 15, 19
    return render_template(
        "hexagon_view.html",
        center_lat=lat, center_lon=lon, zoom=max(min_zoom, min(max_zoom, zoom)),
        min_zoom=min_zoom, max_zoom=max_zoom,
    )


# --------------------------------------------------------------------- #
# JSON API
# --------------------------------------------------------------------- #
@app.route("/api/name", methods=["GET", "POST"])
def api_name():
    """Encode lat/lon to a three-phrase name with confidence scoring."""
    try:
        payload = _encode(_request_values())
        payload["cell_bounds"] = grid.cell_bounds(payload["cell_index"])
        return jsonify(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/lookup", methods=["GET", "POST"])
def api_lookup():
    """Decode a phrase address or a legacy compact name."""
    try:
        name = _request_values().get("name", "")
        if not isinstance(name, str):
            raise ValueError("name must be a string")
        name = name.strip()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not name:
        return jsonify({"error": "name is required"}), 400
    try:
        cell_index = grid.name_to_cell_index(name, NAME_PARTS)
        lat, lon = grid.cell_index_to_lat_lon(cell_index)
        return jsonify({
            "name": grid.cell_index_to_address(cell_index),
            "compact_name": grid.cell_index_to_name(cell_index, NAME_PARTS),
            "legacy_phrase_name": grid.cell_index_to_phrase_name(cell_index),
            "address_version": ADDRESS_VERSION,
            "lat": lat,
            "lon": lon,
            "cell_index": cell_index,
            "cell_bounds": grid.cell_bounds(cell_index),
        })
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.route("/api/batch", methods=["POST"])
def api_batch():
    """Batch encode multiple coordinates.

    Request body: {"points": [{"lat": 40.7128, "lon": -74.0060, "accuracy": 5.0}, ...]}
    """
    try:
        data = request.get_json(silent=True)
    except RequestEntityTooLarge:
        return jsonify({"error": "request body is too large"}), 413
    if not isinstance(data, dict) or not isinstance(data.get("points"), list):
        return jsonify({"error": "JSON body with 'points' array is required"}), 400
    if len(data["points"]) > 1000:
        return jsonify({"error": "too many points (max 1000 per request)"}), 400

    results = []
    for i, pt in enumerate(data["points"]):
        try:
            if not isinstance(pt, dict):
                raise ValueError("point must be an object")
            results.append({"index": i, **_encode(pt)})
        except ValueError as exc:
            results.append({"index": i, "error": str(exc)})
    return jsonify({"results": results, "count": len(results)})


@app.route("/api/grid", methods=["GET", "POST"])
def api_grid():
    """Return the exact address cell boundaries intersecting the viewport."""
    try:
        cells, truncated = _limited_viewport()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"cells": [bounds for _, bounds, _, _ in cells], "truncated": truncated})


@app.route("/api/export/geojson", methods=["GET", "POST"])
def api_export_geojson():
    """Export cell centers inside the bounds as a GeoJSON FeatureCollection."""
    try:
        cells, truncated = _limited_viewport(centers_only=True)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    features = [
        {
            "type": "Feature",
            "properties": {"name": grid.cell_index_to_address(idx),
                           "compact_name": grid.cell_index_to_name(idx, NAME_PARTS),
                           "cell_index": idx, "lat": clat, "lon": clon},
            "geometry": {"type": "Point", "coordinates": [clon, clat]},
        }
        for idx, _, clat, clon in cells
    ]
    return jsonify({
        "type": "FeatureCollection",
        "features": features,
        "count": len(features),
        "truncated": truncated,
        "max_features": MAX_EXPORT_FEATURES,
    })


@app.route("/api/export/csv", methods=["GET", "POST"])
def api_export_csv():
    """Export cell centers inside the bounds as CSV."""
    try:
        cells, truncated = _limited_viewport(centers_only=True)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    lines = ["name,cell_index,lat,lon"]
    for idx, _, clat, clon in cells:
        name = grid.cell_index_to_address(idx)
        lines.append(f"{name},{idx},{clat:.12f},{clon:.12f}")
    return "\n".join(lines), 200, {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": "attachment; filename=quasi_hex_cells.csv",
        "X-Truncated": str(truncated),
    }


@app.route("/api/place", methods=["GET", "POST"])
def api_place():
    """Reverse geocode coordinates when the deployment enables it."""
    if not app.config["REVERSE_GEOCODING_ENABLED"]:
        return jsonify({"error": "reverse geocoding is disabled"}), 404
    try:
        lat, lon = _coordinates(_request_values())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(reverse_geocode(round(lat, 6), round(lon, 6)))


@app.route("/api/health")
def api_health():
    """Liveness/readiness probe (used by Docker HEALTHCHECK and monitoring)."""
    return jsonify({
        "status": "ok",
        "version": __version__,
        "dict_version": DICT_VERSION,
        "phrase_version": PHRASE_VERSION,
        "address_version": ADDRESS_VERSION,
        "compound_vocabulary_size": VOCABULARY_SIZE,
        "compound_capacity": VOCABULARY_SIZE ** 3,
        "phrase_combinations": grid.total_cells,
        "name_parts": len(NAME_PARTS),
        "total_cells": grid.total_cells,
    })


# --------------------------------------------------------------------- #
# PWA assets
# --------------------------------------------------------------------- #
@app.route("/manifest.json")
def manifest():
    return send_from_directory(APP_DIR, "manifest.json",
                               mimetype="application/manifest+json")


@app.route("/service-worker.js")
def service_worker():
    return send_from_directory(APP_DIR, "service-worker.js",
                               mimetype="application/javascript")


if __name__ == "__main__":
    server_cfg = CONFIG.get("server", {})
    host = server_cfg.get("host", "127.0.0.1")
    port = int(server_cfg.get("port", 5000))
    debug = bool(server_cfg.get("debug", False))
    print(f"Quasi-Hex v{__version__} (dictionary {DICT_VERSION}, "
          f"{len(NAME_PARTS):,} parts, {grid.total_cells:,} cells)")
    print(f"Starting dev server at http://{host}:{port}")
    app.run(debug=debug, host=host, port=port)
