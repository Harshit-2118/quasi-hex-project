"""Bounded startup inventory; never inspect request data or arbitrary environment values."""

import os
import re
import ssl
import sys
from datetime import datetime, timezone
from importlib.metadata import distributions


def collect_runtime_evidence():
    """Observe this interpreter; Render identity fields are declarations, not attestations."""
    errors = []
    packages = []
    try:
        for distribution in distributions():
            name = distribution.metadata.get("Name", "")
            version = distribution.version
            if name and version:
                packages.append({"name": name, "version": version})
            if len(packages) >= 128:
                errors.append("Package inventory reached the 128 distribution limit")
                break
    except Exception:
        # Metadata failures must neither disclose paths nor stop the application.
        errors.append("Package metadata could not be completely inspected")
    packages.sort(key=lambda item: (item["name"].lower(), item["version"]))
    on_render = os.environ.get("RENDER") == "true"
    service = os.environ.get("RENDER_SERVICE_ID", "")
    service = service if re.fullmatch(r"srv-[a-z0-9-]{1,80}", service) else None
    commit = os.environ.get("RENDER_GIT_COMMIT", "")
    commit = commit if re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit) else None
    return {
        "schemaVersion": "1.0",
        "snapshot": {
            "schemaVersion": "1.0",
            "collectedAt": datetime.now(timezone.utc).isoformat(),
            "environmentId": "render:" + (service or "unidentified") if on_render else "local:gunicorn",
            "origin": "deployed" if on_render else "local",
            "imageDigest": None,
            "pythonVersion": sys.version.split()[0],
            "opensslVersion": ssl.OPENSSL_VERSION,
            "packages": packages,
            "errors": errors,
        },
        "deployment": {
            "serviceId": service if on_render else None,
            "commit": commit if on_render else None,
            "evidence": "Runtime environment declarations; image digest and independent deployment association require confirmation",
        },
        "transport": {
            "listener": "HTTP; no in-process TLS configured",
            "negotiatedGroup": "unknown; startup metadata is not a handshake probe",
            "postQuantumAuthentication": "not established",
        },
    }
