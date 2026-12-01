"""API tests using Flask's test client (no network needed)."""

import json


def test_index_served(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Quasi-Hex Namer" in resp.data


def test_hex_view_served(client):
    resp = client.get("/hex-view?lat=40.7128&lon=-74.006&zoom=18")
    assert resp.status_code == 200
    assert b"Address Grid" in resp.data


def test_hex_view_legacy_alias(client):
    resp = client.get("/hexagon_view.html?lat=40.7128&lon=-74.006")
    assert resp.status_code == 200


def test_hex_view_validates_input(client):
    resp = client.get("/hex-view?lat=999&lon=0")
    assert resp.status_code == 400


def test_api_name_encodes(client):
    resp = client.get("/api/name?lat=40.7128&lon=-74.0060&accuracy=5")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["name"]
    assert 0.0 <= data["confidence"] <= 1.0
    assert isinstance(data["cell_index"], int)
    assert data["stable"] in (True, False)
    assert data["accuracy_m"] == 5.0


def test_api_name_rejects_missing_args(client):
    resp = client.get("/api/name")
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_api_name_rejects_bad_lat(client):
    resp = client.get("/api/name?lat=95&lon=0")
    assert resp.status_code == 400


def test_api_lookup_roundtrip(client):
    encoded = client.get("/api/name?lat=51.5074&lon=-0.1278").get_json()
    resp = client.get("/api/lookup", query_string={"name": encoded["name"]})
    assert resp.status_code == 200
    data = resp.get_json()
    assert abs(data["lat"] - 51.5074) < 0.001
    assert abs(data["lon"] + 0.1278) < 0.001
    assert data["cell_index"] == encoded["cell_index"]


def test_api_lookup_unknown_name(client):
    resp = client.get("/api/lookup?name=zzzzzzzzzzzzzzzzzzzzzzzz")
    assert resp.status_code == 404


def test_api_lookup_requires_name(client):
    resp = client.get("/api/lookup")
    assert resp.status_code == 400


def test_api_batch(client):
    payload = {
        "points": [
            {"lat": 40.7128, "lon": -74.0060, "accuracy": 5},
            {"lat": 51.5074, "lon": -0.1278, "accuracy": 10},
            {"lat": "not-a-number", "lon": 0},
        ]
    }
    resp = client.post("/api/batch",
                       data=json.dumps(payload),
                       content_type="application/json")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["count"] == 3
    assert data["results"][0]["name"]
    assert data["results"][1]["name"]
    assert "error" in data["results"][2]


def test_api_batch_validates_body(client):
    resp = client.post("/api/batch", data="{}",
                       content_type="application/json")
    assert resp.status_code == 400


def test_reverse_geocoding_is_disabled_by_default(client, monkeypatch):
    def unexpected_lookup(*args):
        raise AssertionError("disabled endpoint called the provider")

    monkeypatch.setattr("app.reverse_geocode", unexpected_lookup)
    response = client.get("/api/place?lat=40.7128&lon=-74.006")
    assert response.status_code == 404
    assert response.get_json() == {"error": "reverse geocoding is disabled"}


def test_reverse_geocoding_can_be_enabled(client, monkeypatch):
    def lookup(lat, lon):
        assert (lat, lon) == (40.7128, -74.006)
        return {"place": "New York"}

    monkeypatch.setitem(client.application.config, "REVERSE_GEOCODING_ENABLED", True)
    monkeypatch.setattr("app.reverse_geocode", lookup)
    response = client.get("/api/place?lat=40.7128&lon=-74.006")
    assert response.status_code == 200
    assert response.get_json() == {"place": "New York"}


def test_api_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["dict_version"] == "v1"
    assert data["name_parts"] >= 18_947
    assert data["total_cells"] > 6_800_000_000_000


def test_api_export_csv(client):
    resp = client.get("/api/export/csv?south=40.71&west=-74.01&north=40.715&east=-74.005")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("text/csv")
    lines = resp.get_data(as_text=True).strip().splitlines()
    assert lines[0] == "name,cell_index,lat,lon"
    assert len(lines) > 1
    assert len(lines[0].split(",")) == 4


def test_api_export_geojson(client):
    resp = client.get("/api/export/geojson?south=40.71&west=-74.01&north=40.715&east=-74.005")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["type"] == "FeatureCollection"
    assert data["count"] == len(data["features"]) > 0
    feature = data["features"][0]
    assert feature["properties"]["name"]
    assert feature["geometry"]["type"] == "Point"


def test_api_export_validates_bounds(client):
    resp = client.get("/api/export/csv?south=10&west=0&north=5&east=1")
    assert resp.status_code == 400
    resp = client.get("/api/export/csv")
    assert resp.status_code == 400


def test_pwa_assets_served(client):
    manifest = client.get("/manifest.json")
    assert manifest.status_code == 200
    assert manifest.headers["Content-Type"].startswith("application/manifest+json")

    sw = client.get("/service-worker.js")
    assert sw.status_code == 200
    assert b"CACHE_NAME" in sw.data

    icon = client.get("/static/icons/icon-192.png")
    assert icon.status_code == 200
