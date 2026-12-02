"""Readiness must tolerate a listening port before Gunicorn accepts HTTP."""

from contextlib import contextmanager
from http.client import RemoteDisconnected
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from tools import smoke_demo


@pytest.mark.parametrize("startup_error", [ConnectionResetError, RemoteDisconnected])
def test_smoke_retries_transient_startup_and_checks_the_app(client, monkeypatch, startup_error):
    attempts = 0

    @contextmanager
    def open_request(request, timeout):
        nonlocal attempts
        url = urlsplit(request.full_url)
        if url.path == "/api/health":
            attempts += 1
            if attempts == 1:
                raise startup_error("server is starting")
        response = client.open(
            url.path + ("?" + url.query if url.query else ""),
            method=request.get_method(), data=request.data,
            content_type="application/json",
        )
        yield SimpleNamespace(status=response.status_code, read=response.get_data)

    monkeypatch.setattr(smoke_demo, "urlopen", open_request)
    monkeypatch.setattr(smoke_demo.time, "sleep", lambda seconds: None)
    smoke_demo.check_demo("http://demo.test")
    assert attempts == 2


def test_smoke_stops_when_startup_deadline_expires(monkeypatch):
    def reset(request, timeout):
        raise ConnectionResetError("server never became ready")

    monkeypatch.setattr(smoke_demo, "urlopen", reset)
    with pytest.raises(ConnectionResetError):
        smoke_demo.check_demo("http://demo.test", wait_seconds=0)
