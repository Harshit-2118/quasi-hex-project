# Location URL and response-storage patch

Prepared December 5, 2026 (IST), against application commit
`66a51549cc6e6d4754dbe265f155cb8249734a2d`. This patch is for review and source
publication. Production deployment and deployed verification are pending.

## Resulting behavior

Selecting a location no longer writes coordinates or the reversible name into
the page URL. The browser sends encode, lookup, grid and export values in JSON
POST bodies to fixed API paths. Detailed-map navigation submits a transient form
POST to `/hex-view` in a new tab with `noopener`. CSV/GeoJSON exports download
blobs with fixed filenames rather than opening viewport-bearing URLs.

Existing GET API clients and incoming map links remain compatible. The early
privacy script captures a legacy link's values in page memory, removes known
location query fields from the current URL, and lets the existing lookup run.
Detailed-map legacy queries are still validated by the server. Newly emitted UI
requests do not use those query formats. The old link has already reached the
browser/provider before cleanup, so this is not historical erasure. If JavaScript
is disabled or fails to load, legacy URL cleanup cannot run.

All `/api/*` responses use `Cache-Control: no-store`, including health, disabled
routes, malformed input, oversized bodies, method rejection and internal errors.
Map pages and detailed-map validation errors use the same policy. Pragma/Expires
are included for older caches. Static assets retain their existing cache behavior.
The service worker version changes; the map helper gets a new query-versioned
asset URL to prevent an existing worker serving the old GET-based helper during
the first updated page load. The new privacy helper is part of the app shell.

`no-store` instructs HTTP caches; it does not attest to browser history, form
resubmission/session restoration, extensions, user downloads, provider logs or
explicit Cache Storage behavior. The worker continues to bypass non-GET, API and
cross-origin interception. It intentionally retains a location-free app shell.
Existing caches/history/logs are not purged by this patch. Third-party OSM tile
paths still reveal the viewed region, and Leaflet remains CDN-hosted. The
conditional geocoder's memory-cache policy is unchanged. No E2E PQ claim follows
from these privacy changes; Render's HTTP hop and final image identity stay blocked.

## Compatibility and verification

Run from a clean checkout:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
ruff check .
node --test tests/location-privacy.test.cjs
# Start the app on loopback, then in another terminal:
python tools/smoke_demo.py http://127.0.0.1:5000
python tools/smoke_location_privacy.py http://127.0.0.1:5000
```

The HTTP privacy checker uses public synthetic zero coordinates and verifies 17
responses, canonical name/cell/bounds parity, legacy GET, JSON POST, batch,
GeoJSON/CSV, disabled geocoder, invalid inputs, framework errors and detailed-map
form POST. Pytest also covers 413/500/HEAD handling, malformed body rejection,
enabled-geocoder mocks and static/header boundaries. JavaScript tests cover URL
cleanup, body construction/cancellation, form submission, download errors/blob
cleanup and wrapped viewport geometry. CI runs Python 3.10/3.12 and these Node
tests, plus real Gunicorn HTTP smoke checks in read-only containers on both
configured ports. Check the PR's actual CI result before merging; workflow
definitions alone are not passing evidence.

Local Windows validation: **154 Python tests passed, 5 skipped**, six Node tests
passed and Ruff passed. Skips include platform/optional-dependency controls;
Linux/Gunicorn and optional H3 coverage is delegated to the existing CI jobs.
The [staging record](evidence/location-privacy-staging-2026-12-05.json) records
before/candidate/restored-baseline HTTP observations, not a production rollback.

Chrome on Windows verified a synthetic legacy link resolves while the current
URL becomes `/`, main-map clicks retain that clean URL, detailed map opens at the
correct center using `/hex-view`, detailed cell lookups and grid preview work,
and CSV/GeoJSON files download with synthetic viewport content. The browser
download-event hook timed out for CSV; the completed file, content and POST 200
were verified separately. No personal GPS or clipboard was used. Firefox, Safari,
Edge, real mobile, GPS/clipboard and PWA offline/recovery tests remain pending.
The installed Chrome binary was 158.0.8127.89; no browser TLS group was measured.

For a later staging/production rollout, repeat both HTTP tools against the
authorized endpoint and verify browser actions through the actual deployed edge.
In network tooling, expect POST bodies with no coordinate/name/bounds query for
new UI requests. Check errors and exported-file contents too. Use synthetic data.
Test a browser that previously installed the service worker as well as a clean
profile; verify worker activation and versioned helper loading. A refresh should
start the main map without restoring a selection. Detailed-map POST refresh may
offer browser form resubmission; this is a browser-retention boundary, not a
location permalink. Record denied-permission and offline/reconnect behavior in
the required client matrix rather than assuming them from desktop Chrome.

## Rollback preparation

No database, vocabulary or address-format migration is needed. The known source
baseline is `66a51549cc6e6d4754dbe265f155cb8249734a2d`, which already includes the
restricted Gunicorn logging fix. Before any production deployment, reconfirm the
live deployment and record an eligible retained rollback artifact, source SHA,
settings and auto-deploy state. The last recorded Render baseline is
`dep-dc9hgvc9v7es73ermq6g`; its continued availability has not been rechecked here.
The final image digest remains unavailable and blocked.

Rollback triggers: failed readiness; incorrect name/cell/bounds results; broken
lookup, detailed map or exports; missing no-store policy at the deployed edge;
browser errors or incompatibility with required clients; service-worker update
failures. Pause rollout if any occurs and retain scoped synthetic evidence.

For an authorized Render rollback, restore the confirmed eligible baseline
artifact, wait for live status, verify source identity/settings and rerun the
baseline `tools/smoke_demo.py`. The new privacy checker is expected to fail on the
old backend: it has no POST location APIs or no-store policy. Recheck the older UI
after worker update and full reload/closing old tabs; a still-open new UI will
receive 405 from the old backend. Do not interpret that mixed-version state as
successful rollback compatibility. The versioned asset and worker cleanup reduce
stale-cache risk but do not update already-running page code. Do not automatically
erase user history, downloads or unrelated site data.

If artifact rollback is unavailable, prepare a reviewed source revert of the
privacy commit (or the merged PR with the correct mainline), rerun the baseline
suite, and deploy through the usual authorized process. Do not force-reset the
shared branch. Reconfirm production eligibility/settings before acting.

Restoring this baseline also restores location-bearing UI URLs and absent
no-store headers. It preserves the earlier access-log fix but cannot undo data
already disclosed or retained. Local snapshot restoration is tested separately
from provider artifact rollback; **no production rollback has been performed**.
