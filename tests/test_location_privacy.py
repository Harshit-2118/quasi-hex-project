"""Location POST compatibility and storage policy, including error paths."""

import pytest

BOUNDS = {"south": -0.0001, "west": -0.0001, "north": 0.0001, "east": 0.0001}


@pytest.mark.parametrize("path,values", [
    ("/api/name", {"lat": 0, "lon": 0}),
    ("/api/lookup", {"name": "magicpumpkin.wackyplum.wonkypine"}),
    ("/api/grid", BOUNDS),
    ("/api/export/geojson", BOUNDS),
    ("/api/export/csv", BOUNDS),
    ("/api/place", {"lat": 0, "lon": 0}),
])
def test_post_matches_legacy_get_without_query(client, path, values):
    before = client.get(path, query_string=values)
    after = client.post(path, json=values)
    assert before.status_code == after.status_code
    assert before.data == after.data
    assert before.content_type == after.content_type
    assert after.request.query_string == b""
    assert after.headers["Cache-Control"] == "no-store"
    if path.endswith("csv"):
        assert after.headers["Content-Disposition"].endswith('filename=quasi_hex_cells.csv')


@pytest.mark.parametrize("path", [
    "/api/name", "/api/lookup", "/api/grid", "/api/export/geojson", "/api/export/csv",
])
@pytest.mark.parametrize("body", [[], 123, {"name": ["bad"]}])
def test_post_invalid_values_do_not_fall_back_to_query(client, path, body):
    response = client.post(path + "?lat=0&lon=0", json=body)
    assert response.status_code == 400
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("path", ["/hex-view", "/hexagon_view.html"])
def test_detailed_map_post_matches_get(client, path):
    values = {"lat": 0, "lon": 0, "zoom": 18, "buffer_km": 2}
    before = client.get(path, query_string=values)
    after = client.post(path, data=values)
    assert after.status_code == 200
    assert after.data == before.data
    assert after.request.query_string == b""
    assert after.headers["Cache-Control"] == "no-store"
    assert client.post(path, data={"lat": 999, "lon": 0}).status_code == 400


@pytest.mark.parametrize("method,path,kwargs,status", [
    ("get", "/api/name?lat=0&lon=0", {}, 200),
    ("head", "/api/name?lat=0&lon=0", {}, 200),
    ("get", "/api/health", {}, 200),
    ("get", "/api/not-a-route", {}, 404),
    ("put", "/api/name", {}, 405),
    ("post", "/api/name", {"data": "{", "content_type": "application/json"}, 400),
    ("post", "/api/name", {"data": " " * (256 * 1024 + 1),
                             "content_type": "application/json"}, 413),
    ("post", "/api/batch", {"json": {"points": [{"lat": 0, "lon": 0}]}}, 200),
    ("post", "/api/batch", {"json": {}}, 400),
    ("get", "/", {}, 200),
    ("get", "/hex-view?lat=999", {}, 400),
])
def test_storage_headers_cover_success_and_framework_errors(client, method, path, kwargs, status):
    response = getattr(client, method)(path, **kwargs)
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["Expires"] == "0"


def test_privacy_headers_cover_internal_errors(client, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("synthetic internal failure")

    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    monkeypatch.setattr("app._encode", broken)
    response = client.post("/api/name", json={"lat": 0, "lon": 0})
    assert response.status_code == 500
    assert response.headers["Cache-Control"] == "no-store"


def test_post_enabled_geocoder_and_invalid_body(client, monkeypatch):
    monkeypatch.setitem(client.application.config, "REVERSE_GEOCODING_ENABLED", True)
    monkeypatch.setattr("app.reverse_geocode", lambda lat, lon: {"place": "synthetic"})
    assert client.post("/api/place", json={"lat": 0, "lon": 0}).get_json() == {
        "place": "synthetic",
    }
    assert client.post("/api/place", json=[]).status_code == 400


def test_app_shell_keeps_static_cache_policy_and_privacy_asset_order(client):
    for path in ("/", "/hex-view"):
        page = client.get(path).get_data(as_text=True)
        assert page.index('location-privacy.js') < page.index('https://unpkg.com')
        assert 'map-grid.js?v=privacy-1' in page
    assert client.get('/static/map-grid.js?v=privacy-1').headers['Cache-Control'] != 'no-store'
    worker = client.get('/service-worker.js').get_data(as_text=True)
    assert 'v1.2.1-location-privacy' in worker
    assert './static/location-privacy.js' in worker
