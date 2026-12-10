# Gunicorn control-socket fix and rollback

Prepared December 10, 2026 (IST), against source commit
`f7a0cb92ce3677f8c2408d577a8a49f3bb9188b3`. The patch is a source change for
review. It has not been merged or deployed to Render by this task.

## Cause and change

The December 5 live rollout observed Gunicorn 27.0.1 emitting a control-server
permission error for `/.gunicorn`; the same error existed in the prior rollout.
The HTTP service continued serving the checked requests. These are historical
observations, not a new inspection of the current production process.

Gunicorn 25.1 introduced a control interface enabled by default. It creates a
Unix socket under an existing XDG runtime directory or a home-relative
`.gunicorn` directory. The observed path is consistent with a home resolved to
the filesystem root in the non-root container; the live HOME value itself was
not collected. Creating that directory fails for the unprivileged app user.

The app does not use `gunicornc`. Set `control_socket_disable = True` in
`gunicorn.conf.py` to prevent creating this unused administrative socket. Retain
the existing HTTP listener, worker/thread counts, restricted access logging and
runtime-evidence hook. Container user 10001:10001 and filesystem permissions
remain unchanged. This avoids adding an administrative socket or writable home
directory. Process signals remain available for normal lifecycle management.

Sources: [Gunicorn settings](https://gunicorn.org/reference/settings/#control_socket_disable),
[control interface](https://gunicorn.org/guides/gunicornc/),
[27.0.1 socket path selection](https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/config.py),
[27.0.1 arbiter](https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/arbiter.py).
The setting is applicable to Gunicorn 25.1+. Production requirements are unchanged;
the regression CI jobs use the previously observed 27.0.1, while Docker resolves
the production requirements independently and records its actual runtime.

## Tests and evidence

Run normal checks on Windows or Linux:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
ruff check .
node --test tests/location-privacy.test.cjs
```

On Linux, exercise the observed regression runtime and retain structured evidence:

```sh
python -m pip install gunicorn==27.0.1
QS_GUNICORN_EVIDENCE_DIR=validation/control python -m pytest tests/test_gunicorn_control.py -v
```

The Windows configuration test checks that disabling the socket preserves the
listener, workers, threads, log format and startup hook. Actual Gunicorn process
tests require Linux and an unprivileged test user; those tests explicitly skip on
Windows or as root. No local Linux runtime was available on the development host.

Local Windows checks passed: 155 Python tests, eight explicit platform/optional
skips, six Node privacy-helper tests and Ruff. Consult the PR's actual CI results
for the real Linux and non-root container outcomes; the workflow definition is
not itself passing evidence.

The Linux test starts real Gunicorn with an unwritable synthetic HOME and removes
inherited XDG/Gunicorn argument overrides. It uses a saved copy of the exact
`f7a0cb9` config for the before and restored stages. Before/restored require an
actual control-server permission error while both app smoke and the 17 privacy
HTTP checks pass. After requires the positive debug message that the socket is
disabled, no control/permission error, working app/privacy requests, successful
HUP worker reload followed by repeated smoke checks, and graceful SIGTERM exit.
Only synthetic coordinates are used. Test evidence records versions, config hash,
stage outcomes and scope; it does not publish raw request logs.

CI also runs the patched production image as non-root with a read-only root
filesystem and `/tmp` tmpfs, on ports 5000 and 10000. After app/privacy smoke checks,
it verifies the effective Gunicorn setting, startup/runtime/access-log signals,
and absence of control-server/permission errors in the collected container log.
The structured result is uploaded with the existing container runtime artifact.
These controls do not constitute Render deployment verification.

## Rollback and later deployment verification

No application data, dependency, vocabulary or address-format migration is needed.
The source baseline is `f7a0cb9`, which already includes the logging, URL and
no-store fixes. The before/restored fixture preserves those protections; it is
different from the older access-log negative-control fixture.

Rollback triggers include failed readiness, broken app/privacy behavior,
unexpected process exits, failed signal-driven reload/shutdown, or discovering a
real operational dependency on `gunicornc`. The prepared source rollback is a
reviewed revert of this patch (use the correct mainline if reverting a merge),
followed by tests and the usual authorized rollout. It restores the old optional
control-socket default and may restore the permission error; it does not remove
the earlier privacy fixes. Do not grant root privileges or broad directory/socket
permissions as an implicit rollback step.

Before a separately authorized Render deployment, reconfirm the current live
source/deploy, settings, auto-deploy state and eligible retained rollback artifact.
The last recorded deployment for `f7a0cb9` was `dep-dc9p3j3rjlhs73fp0fg0`; its
current state and artifact eligibility have not been rechecked here. Wait for the
candidate to become live and verify exact commit identity. Then run both
`tools/smoke_demo.py` and `tools/smoke_location_privacy.py` against the public HTTPS
origin. Review a bounded new-instance startup/request log window for positive
startup, runtime and successful request entries as well as absence of the old
error. Empty error searches alone are insufficient. Compare startup inventory and
retain the deploy association; a runtime version is not transport evidence.

If rollback becomes necessary, restore the confirmed eligible prior artifact,
wait for live status, verify its source/settings and rerun app/privacy smoke.
For source restoration or artifact rollback, the old URL/no-store protections
should remain intact at `f7a0cb9`. Reconfirm browser/worker behavior where relevant.
Local/CI config restoration is not a production artifact rollback rehearsal.
No production rollback has been performed for this patch. The Render HTTP gap
and final application-image digest remain blocked; this is runtime hardening,
not a deployed post-quantum migration.
