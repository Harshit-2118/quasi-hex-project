import math

import pytest

from quasi_hex_grid import QuasiHexGrid, load_config_defaults


@pytest.mark.parametrize("query", ["zoom=bad", "buffer_km=oops", "buffer_km=nan", "lat=inf"])
def test_detailed_map_rejects_invalid_parameters(client, query):
    assert client.get(f"/hex-view?{query}").status_code == 400


@pytest.mark.parametrize("body", [1, "points", ["points"], None, {"points": {}}])
def test_batch_requires_a_json_object_with_a_points_list(client, body):
    assert client.post("/api/batch", json=body).status_code == 400


def test_batch_keeps_valid_points_and_reports_bad_rows(client):
    response = client.post("/api/batch", json={"points": [
        {"lat": 40.7128, "lon": -74.006},
        None,
        {"lat": False, "lon": 0},
        {"lat": 0, "lon": "inf"},
        {"lat": 0, "lon": 0, "accuracy": -1},
    ]})
    assert response.status_code == 200
    results = response.get_json()["results"]
    assert results[0]["name"].count(" / ") == 2
    assert results[0]["compact_name"] == "clamrotoparthashbubblevo"
    assert [item["index"] for item in results] == list(range(5))
    assert all("error" in item for item in results[1:])


def test_batch_body_limit_returns_a_json_error(client):
    response = client.post("/api/batch", data=" " * (256 * 1024 + 1),
                           content_type="application/json")
    assert response.status_code == 413
    assert "error" in response.get_json()


@pytest.mark.parametrize("accuracy", ["nan", "inf", "-1", "invalid"])
def test_api_rejects_invalid_accuracy(client, accuracy):
    response = client.get(f"/api/name?lat=0&lon=0&accuracy={accuracy}")
    assert response.status_code == 400
    assert "accuracy" in response.get_json()["error"]


@pytest.mark.parametrize("latitude", [-90, 90])
def test_pole_round_trip_keeps_a_valid_center(grid, parts, latitude):
    index = grid.lat_lon_to_cell_index(latitude, 0)
    name = grid.cell_index_to_name(index, parts)
    lat, lon = grid.name_to_lat_lon(name, parts)
    assert -90 <= lat <= 90
    assert grid.lat_lon_to_cell_index(lat, lon) == index


def test_wrapped_longitudes_have_the_same_confidence(grid, parts):
    original = grid.lat_lon_to_name_with_confidence(40.7128, -74.006, 5, parts)
    wrapped = grid.lat_lon_to_name_with_confidence(40.7128, 285.994, 5, parts)
    assert original == wrapped


def test_gps_accuracy_must_fit_inside_the_cell(grid, parts):
    index = grid.lat_lon_to_cell_index(40.7128, -74.006)
    lat, lon = grid.cell_index_to_lat_lon(index)
    assert not grid.lat_lon_to_name_with_confidence(lat, lon, 50, parts).stable
    assert grid.lat_lon_to_name_with_confidence(lat, lon, 1, parts).stable
    with pytest.raises(ValueError, match="accuracy"):
        grid.encode_with_hysteresis(lat, lon, index, math.nan, parts)


def test_configured_grid_bounds_cover_the_cells_the_encoder_assigns():
    grid = QuasiHexGrid(cell_side_meters=50_000, verbose=False)
    for lat, lon in [(0, 0), (23, 179.99), (23, -179.99), (-89.9, 45)]:
        index = grid.lat_lon_to_cell_index(lat, lon)
        south, west, north, east = grid.cell_bounds(index)
        assert south <= lat < north and west <= lon < east
        assert list(grid.cells_in_bounds(south, west, north, east)) == [
            (index, (south, west, north, east)),
        ]


def test_app_uses_one_geometry_for_map_encode_and_lookup(client):
    assert b"/static/map-grid.js" in client.get("/").data
    assert b"/static/map-grid.js" in client.get("/hex-view").data
    data = client.get("/api/name?lat=40.7128&lon=-74.006").get_json()
    lookup = client.get("/api/lookup", query_string={"name": data["name"]}).get_json()
    assert lookup["cell_bounds"] == data["cell_bounds"]
    south, west, north, east = data["cell_bounds"]
    viewport = client.get("/api/grid", query_string={
        "south": south, "west": west, "north": north, "east": east,
    }).get_json()
    assert viewport == {"cells": [data["cell_bounds"]], "truncated": False}


def test_export_includes_exactly_the_centers_inside_bounds(client):
    bounds = {"south": 40.7126, "west": -74.0062, "north": 40.713, "east": -74.0058}
    data = client.get("/api/export/geojson", query_string=bounds).get_json()
    assert data["count"] == 19
    for feature in data["features"]:
        lon, lat = feature["geometry"]["coordinates"]
        assert bounds["south"] <= lat <= bounds["north"]
        assert bounds["west"] <= lon <= bounds["east"]


def test_viewport_crosses_antimeridian_and_reports_truncation(client, monkeypatch):
    bounds = {"south": 10, "west": 179.9999, "north": 10.0001, "east": -179.9999}
    data = client.get("/api/grid", query_string=bounds).get_json()
    assert any(cell[3] == 180 for cell in data["cells"])
    assert any(cell[1] == -180 for cell in data["cells"])
    assert not data["truncated"]

    monkeypatch.setattr("app.MAX_EXPORT_FEATURES", len(data["cells"]))
    assert not client.get("/api/grid", query_string=bounds).get_json()["truncated"]
    monkeypatch.setattr("app.MAX_EXPORT_FEATURES", 1)
    limited = client.get("/api/grid", query_string=bounds).get_json()
    assert len(limited["cells"]) == 1 and limited["truncated"]


def test_dictionary_capacity_prevents_address_collisions(grid, parts):
    with pytest.raises(ValueError, match="too small"):
        grid.cell_index_to_name(0, parts[:2])


def test_config_resolves_relative_dictionary_beside_yaml(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("database:\n  db_path: data/words.db\n", encoding="utf-8")
    assert load_config_defaults(str(config))["db_path"] == str(tmp_path / "data" / "words.db")
