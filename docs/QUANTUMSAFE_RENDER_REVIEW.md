# Render-only confidentiality review and prepared patch

Reviewed December 5, 2026. This is a preparation checkpoint, not a completed
post-quantum deployment migration. The application owner chose to keep Render.

## Observed deployment

Render identifies `quasi-hex-demo` as a free Docker web service in Singapore,
linked to this repository's `main` branch. Auto-deploy is off. The live deploy
references `d85319d65087ee13dcd1282379c0ef3738fd3ec8`. Startup logs identify
Gunicorn 27.0.1 listening on HTTP port 10000. The live service's health-check
path is empty (TCP checks), although `render.yaml` declares `/api/health`.
Do not assume the Blueprint currently controls those service settings.

Authenticated requests to `/api/health` returned 200 and app version 1.2.0 with
v2 addresses. `/api/place?lat=0&lon=0` returned the expected disabled-geocoder 404.
A fresh OpenSSL 3.5.7 probe validated the certificate and TLS 1.3
X25519MLKEM768, both with default groups and with a hybrid-only offer.
Those observations cover that client-to-edge connection and time.

Python's exact deployed version, linked OpenSSL version and full installed package
set are still unknown. The Dockerfile's Python tag and dependency constraints do
not prove those runtime values. Historical build logs identify a base-image digest
and an installed package set, but cached build observations are not live process
attestations. The free instance has no SSH or Dashboard shell access.

## PQ migration state: blocked

Render's load balancer terminates client TLS and forwards HTTP to the process.
The app's observed HTTP listener is consistent with that documented architecture.
There is no evidence that this provider hop has application-controlled hybrid TLS.
We have not packet-captured Render's internal network or asserted that all
provider infrastructure lacks other protections.

Changing Gunicorn's TLS settings, its Python version, or this Dockerfile cannot
make standard Render web ingress pass the client's TLS session through to the app.
Putting another TLS proxy in this container would still leave the preceding
edge-to-container HTTP hop. Therefore no such configuration is included.

State: **blocked by provider-controlled ingress**. Owner: application owner for
scope and hosting decisions; Render for the managed ingress. A supported provider
mechanism or a separately reviewed application-layer encryption design would be
needed to close this boundary while keeping Render. Neither has been established
here. No custom cryptographic protocol is introduced to bypass this constraint.

PQ certificate authentication remains unestablished. Classical clients can still
connect; their successful connections must not be described as PQ-protected.
Browser CDN/tile requests are separate connections. The disabled server-side
geocoder is not evidence of an active outbound TLS migration requirement.

References: [Render web-service ingress](https://render.com/docs/web-services#connecting-from-the-public-internet),
[free-instance shell limitations](https://render.com/docs/free#other-limitations),
[default runtime identity fields](https://render.com/docs/environment-variables).

## Actual fix prepared: location query logging

The live Gunicorn access stream recorded a deliberately synthetic request with
`lat=0&lon=0` and a unique probe query marker. This confirms request parameters can
be persisted in application logs even when external TLS is hybrid. No real user
coordinates were queried or retrieved for this check.

The patch changes the Gunicorn access format to retain method, response status,
byte count and duration. It omits request targets, query strings, client IP,
referrer and user-agent fields. API requests and responses remain compatible.
This reduces sensitive-data retention; it does not encrypt the provider hop or
turn the application into an end-to-end PQ-secured system. Existing logs are not
retroactively removed. Browser URLs/history, provider request logs and other
logging systems remain outside this patch's guarantee.

Gunicorn startup now emits one `QUANTUMSAFE_RUNTIME` JSON record with observed
Python/OpenSSL/package versions. It does not dump the environment, request data,
filesystem paths, credentials or private keys, and it adds no public endpoint.
Only documented Render service/commit identity variables are considered, with
syntax checks. These remain environment declarations, not signed attestations.
The resolved image digest stays unknown. Package enumeration is bounded and
metadata errors are reported without failing application startup.

## Before, after, compatibility and rollback checks

On Linux, run:

~~~sh
python -m pip install -r requirements-dev.txt
QS_GUNICORN_EVIDENCE_DIR=validation/log-privacy python -m pytest tests/test_gunicorn_privacy.py -v
python -m pytest
ruff check .
~~~

The test starts the real Gunicorn process three times:

| Stage | Configuration | Required observation |
|---|---|---|
| Before | Exact saved config from the live source commit | Synthetic query, referrer and agent appear |
| After | Patched config | Those markers and coordinate query fields absent; status/timing logs present; runtime inventory emitted |
| Rollback control | Saved original config restored | Original logging behavior returns; API compatibility remains |

Every stage checks health, encode, lookup, batch, invalid-coordinate rejection
and disabled-geocoder behavior. Python 3.10/3.12 CI runs the suite and uploads
structured stage results. Existing container tests exercise non-root/read-only
operation and ports 5000 and 10000; they also export the actual test-container
runtime snapshot and image ID. These are staging/CI observations, not deployed
Render after evidence. The rollback control verifies configuration restoration,
not a Render artifact rollback rehearsal.

## Production verification and rollback procedure

Production deployment is a later explicit action. Before deploying the reviewed
commit, record the current live deploy ID, source commit, settings and eligible
retained rollback artifact. Confirm its availability in Render's Deploys page.
Use the actual `/api/health` and smoke checks because the current service has TCP
health checks. Keep auto-deploy off during the controlled change.

After the candidate becomes `live`, confirm its deploy ID and exact commit, repeat
the authenticated hybrid and classical-only probes, and run:

~~~sh
python tools/smoke_demo.py https://quasi-hex-demo.onrender.com
~~~

Submit a synthetic location query with a unique marker. Inspect the application
access stream for the expected status/timing entry and absence of that marker;
inspect error logs separately. Do not treat an empty log query as proof of absence.
Save the complete new startup record privately, then extract the snapshot:

~~~sh
python tools/extract_runtime_snapshot.py runtime.log deployed-snapshot.json
# From the QuantumSafe checkout:
npm run validate:report -- snapshot /path/to/deployed-snapshot.json
npm run scan -- /path/to/quasi-hex-project --python-snapshot /path/to/deployed-snapshot.json --format json --output reviewed-inventory.json
~~~

If identity, readiness, API compatibility, startup inventory or privacy checks fail,
roll back to the recorded eligible previous deploy via Render's Deploys page.
Wait until the resulting deploy is live, verify its source identity and rerun the
health/API smoke checks. Record the resulting auto-deploy setting. A rollback of
this patch restores the prior logging exposure; restrict access to those logs.
Do not purge operational evidence or change retention policies implicitly.

Render rollback reuses retained artifacts and selected settings; it does not undo
external writes or delete existing logs. No application data migration is required
by this patch. See [Render rollback behavior](https://render.com/docs/rollbacks).
The Render production deploy, deployed after-checks and artifact rollback are
**pending** until the owner authorizes that concrete rollout.
