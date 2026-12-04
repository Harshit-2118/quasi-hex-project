"""Exercise the real Linux Gunicorn process before, after, and after restoration."""

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Gunicorn requires a POSIX runtime; exercised in Linux CI")
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("phase", ["before", "after", "rollback"])
def test_real_server_log_privacy_and_compatibility(phase, tmp_path):
    config = ROOT / ("gunicorn.conf.py" if phase == "after" else "tests/fixtures/gunicorn_before.conf.py")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    for key in ("GUNICORN_CMD_ARGS", "RENDER", "RENDER_SERVICE_ID", "RENDER_GIT_COMMIT"):
        env.pop(key, None)
    # Only public synthetic coordinates and canary strings are used.
    canaries = ["QS_QUERY_CANARY", "QS_REFERRER_CANARY", "QS_AGENT_CANARY"]
    log_path = tmp_path / "gunicorn.log"
    statuses = {}

    def request(path, body=None):
        req = Request(base + path, data=json.dumps(body).encode() if body else None, headers={
            "Content-Type": "application/json", "Referer": "https://example.test/" + canaries[1],
            "User-Agent": canaries[2],
        })
        try:
            response = urlopen(req, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.loads(response.read())

    with log_path.open("w", encoding="utf8") as logs:
        process = subprocess.Popen([
            sys.executable, "-m", "gunicorn", "--config", str(config), "--bind", f"127.0.0.1:{port}",
            "--workers", "1", "--threads", "1", "app:app",
        ], cwd=ROOT, env=env, stdout=logs, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 40
            while True:
                try:
                    status, health = request("/api/health")
                    assert status == 200 and health["status"] == "ok"
                    statuses["health"] = status
                    break
                except (OSError, URLError):
                    if process.poll() is not None or time.monotonic() >= deadline:
                        pytest.fail("Gunicorn startup failed: " + log_path.read_text())
                    time.sleep(0.1)
            statuses["name"], encoded = request("/api/name?lat=0&lon=0&probe=" + canaries[0])
            assert statuses["name"] == 200
            assert encoded["name"] == "magicpumpkin.wackyplum.wonkypine"
            statuses["lookup"], looked_up = request("/api/lookup?name=" + encoded["name"])
            assert statuses["lookup"] == 200 and looked_up["cell_index"] == encoded["cell_index"]
            statuses["batch"], batch = request("/api/batch", {"points": [{"lat": 0, "lon": 0}]})
            assert statuses["batch"] == 200 and batch["results"][0]["name"] == encoded["name"]
            statuses["invalid"], _ = request("/api/name?lat=91&lon=0")
            assert statuses["invalid"] == 400
            statuses["geocoder"], disabled = request("/api/place?lat=0&lon=0")
            assert statuses["geocoder"] == 404 and disabled["error"] == "reverse geocoding is disabled"
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    log_text = log_path.read_text(encoding="utf8")
    if phase == "after":
        assert all(canary not in log_text for canary in canaries)
        assert "lat=" not in log_text and "lon=" not in log_text
        assert "method=GET status=200" in log_text
        assert "method=POST status=200" in log_text
        runtime_line = next(line for line in log_text.splitlines() if "QUANTUMSAFE_RUNTIME " in line)
        runtime = json.loads(runtime_line.partition("QUANTUMSAFE_RUNTIME ")[2])
        assert runtime["snapshot"]["origin"] == "local"
        assert runtime["snapshot"]["pythonVersion"] == sys.version.split()[0]
        assert any(item["name"].lower() == "gunicorn" for item in runtime["snapshot"]["packages"])
    else:
        assert all(canary in log_text for canary in canaries)
        assert "lat=0&lon=0" in log_text
        runtime = None
    evidence_dir = os.environ.get("QS_GUNICORN_EVIDENCE_DIR")
    if evidence_dir:
        evidence = {
            "phase": phase, "environment": "isolated Linux Gunicorn test; not a Render deploy",
            "pythonVersion": sys.version.split()[0], "configSha256": hashlib.sha256(config.read_bytes()).hexdigest(),
            "statuses": statuses, "syntheticQueryVisible": canaries[0] in log_text,
            "syntheticReferrerVisible": canaries[1] in log_text, "syntheticUserAgentVisible": canaries[2] in log_text,
            "runtimeEvidence": runtime, "passed": True,
        }
        destination = Path(evidence_dir)
        destination.mkdir(parents=True, exist_ok=True)
        (destination / (phase + ".json")).write_text(json.dumps(evidence, indent=2) + "\n")
