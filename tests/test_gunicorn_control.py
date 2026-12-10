"""Reproduce the management-socket error and verify config restoration on Linux."""

import hashlib
import importlib.metadata
import json
import os
import runpy
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tests/fixtures/gunicorn_control_before.conf.py"


def test_control_fix_preserves_listener_logging_and_runtime_hook():
    before = runpy.run_path(str(BASELINE))
    after = runpy.run_path(str(ROOT / "gunicorn.conf.py"))
    assert after["control_socket_disable"] is True
    for key in ("bind", "workers", "threads", "accesslog", "errorlog", "access_log_format"):
        assert before[key] == after[key]
    assert callable(after["on_starting"])


@pytest.mark.skipif(os.name == "nt", reason="Real Gunicorn requires Linux; covered in CI")
@pytest.mark.parametrize("stage", ["before", "after", "restored"])
def test_control_socket_error_and_restoration(stage, tmp_path):
    from gunicorn.config import Config

    from tools.smoke_demo import check_demo
    from tools.smoke_location_privacy import check_privacy

    if "control_socket_disable" not in Config().settings:
        pytest.skip("Control interface was introduced in Gunicorn 25.1; older versions have no socket")
    if os.geteuid() == 0:
        pytest.skip("Permission-denied reproduction requires an unprivileged test process")
    home = tmp_path / "readonly-home"
    home.mkdir(mode=0o555)
    env = dict(os.environ)
    for key in ("XDG_RUNTIME_DIR", "GUNICORN_CMD_ARGS", "RENDER", "RENDER_SERVICE_ID", "RENDER_GIT_COMMIT"):
        env.pop(key, None)
    env["HOME"] = str(home)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    config = ROOT / "gunicorn.conf.py" if stage == "after" else BASELINE
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    log_path = tmp_path / "server.log"

    def wait_for(predicate, process, timeout=40):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate(log_path.read_text(encoding="utf-8")):
                return
            assert process.poll() is None, "Gunicorn exited unexpectedly"
            time.sleep(0.1)
        pytest.fail("Gunicorn did not reach the expected lifecycle observation")

    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen([
            sys.executable, "-m", "gunicorn", "--config", str(config),
            "--bind", f"127.0.0.1:{port}", "--workers", "1", "--threads", "1",
            "--log-level", "debug", "app:app",
        ], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            marker = "Control socket disabled" if stage == "after" else "Control server error:"
            wait_for(lambda text: marker in text, process)
            check_demo(origin)
            checks = check_privacy(origin)
            if stage == "after":
                old_boots = log_path.read_text(encoding="utf-8").count("Booting worker with pid:")
                process.send_signal(signal.SIGHUP)
                wait_for(lambda text: text.count("Booting worker with pid:") > old_boots, process)
                check_demo(origin)
                check_privacy(origin)
        finally:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    text = log_path.read_text(encoding="utf-8")
    assert process.returncode == 0, "Expected graceful SIGTERM shutdown"
    assert "QUANTUMSAFE_RUNTIME " in text
    assert "method=POST status=200" in text and "method=GET status=200" in text
    assert "lat=" not in text and "lon=" not in text
    assert not (home / ".gunicorn").exists()
    if stage == "after":
        assert "Control socket disabled" in text
        assert "Control server error:" not in text
        assert "Failed to start control socket:" not in text
        assert "Permission denied" not in text
        assert "Handling signal: hup" in text
    else:
        assert "Control server error:" in text and "Permission denied" in text
    destination = os.environ.get("QS_GUNICORN_EVIDENCE_DIR")
    if destination:
        evidence = {
            "stage": stage, "scope": "Unprivileged Linux Gunicorn with unwritable synthetic HOME; not Render",
            "python": sys.version.split()[0], "gunicorn": importlib.metadata.version("gunicorn"),
            "configSha256": hashlib.sha256(config.read_bytes()).hexdigest(),
            "controlSocketDisabled": stage == "after", "permissionErrorObserved": "Permission denied" in text,
            "privacyHttpChecks": len(checks), "appSmokePassed": True,
            "hupReloadPassed": True if stage == "after" else None, "gracefulShutdownPassed": True,
            "restrictedAccessLogObserved": True, "passed": True,
        }
        out = Path(destination)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"control-{stage}.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
