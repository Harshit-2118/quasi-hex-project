"""Container and hosted-demo WSGI settings."""

import json
import os

from runtime_evidence import collect_runtime_evidence

bind = f"0.0.0.0:{int(os.environ.get('PORT', '5000'))}"
workers = 2
threads = 4
# The app does not use gunicornc; do not create an admin socket under an unwritable HOME.
control_socket_disable = True
accesslog = "-"
errorlog = "-"
# Do not persist location/address query strings, referrers, user agents or client IPs.
# The access stream retains operational counts and timing without request targets.
access_log_format = "method=%(m)s status=%(s)s bytes=%(B)s duration=%(L)s"


def on_starting(server):
    server.log.info("QUANTUMSAFE_RUNTIME %s", json.dumps(collect_runtime_evidence(), separators=(",", ":")))
