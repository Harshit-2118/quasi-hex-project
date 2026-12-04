import json
import ssl
from types import SimpleNamespace

import pytest

import runtime_evidence
from tools.extract_runtime_snapshot import extract_snapshot


def test_inventory_is_runtime_observation_without_secrets(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-synthetic")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "a" * 40)
    monkeypatch.setenv("SECRET_CANARY", "MUST_NEVER_BE_EXPORTED")
    result = runtime_evidence.collect_runtime_evidence()
    assert result["snapshot"]["opensslVersion"] == ssl.OPENSSL_VERSION
    assert result["snapshot"]["origin"] == "deployed"
    assert result["snapshot"]["environmentId"] == "render:srv-synthetic"
    assert result["snapshot"]["imageDigest"] is None
    assert result["deployment"]["commit"] == "a" * 40
    assert "MUST_NEVER_BE_EXPORTED" not in json.dumps(result)
    assert result["transport"]["negotiatedGroup"].startswith("unknown")


def test_bad_identity_and_package_metadata_do_not_leak_or_prevent_startup(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("RENDER_SERVICE_ID", "INVALID_SECRET_CANARY")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "INVALID_SECRET_CANARY")

    def broken():
        raise OSError("PRIVATE_METADATA_PATH_CANARY")

    monkeypatch.setattr(runtime_evidence, "distributions", broken)
    result = runtime_evidence.collect_runtime_evidence()
    assert result["deployment"]["commit"] is None
    assert result["deployment"]["serviceId"] is None
    assert result["snapshot"]["errors"]
    assert "CANARY" not in json.dumps(result)


def test_inventory_is_bounded_and_local_is_not_labelled_deployed(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    package = SimpleNamespace(metadata={"Name": "fixture"}, version="1.0")
    monkeypatch.setattr(runtime_evidence, "distributions", lambda: iter([package] * 200))
    result = runtime_evidence.collect_runtime_evidence()
    assert result["snapshot"]["origin"] == "local"
    assert len(result["snapshot"]["packages"]) == 128
    assert result["snapshot"]["errors"]


def test_extract_latest_complete_snapshot_without_other_logs():
    first = runtime_evidence.collect_runtime_evidence()
    second = runtime_evidence.collect_runtime_evidence()
    second["snapshot"]["environmentId"] = "fixture:latest"
    text = "private request log\nQUANTUMSAFE_RUNTIME " + json.dumps(first)
    text += "\n[INFO] QUANTUMSAFE_RUNTIME " + json.dumps(second)
    text += "\nprivate query value"
    result = extract_snapshot(text)
    assert result["environmentId"] == "fixture:latest"
    assert "private" not in json.dumps(result)


def test_extract_does_not_replace_a_truncated_latest_record_with_stale_evidence():
    text = "QUANTUMSAFE_RUNTIME " + json.dumps(runtime_evidence.collect_runtime_evidence())
    text += "\nQUANTUMSAFE_RUNTIME {truncated"
    with pytest.raises(ValueError, match="Latest runtime record"):
        extract_snapshot(text)
