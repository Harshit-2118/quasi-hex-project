# Live demo deployment

## Current public demo

[Open Quasi-Hex](https://quasi-hex-demo.onrender.com)

The current demo runs the Docker image from commit 6997603 on the Free plan
in Singapore. It was created directly through the Render integration. Automatic
redeploys are disabled, so a GitHub push alone does not update the live demo.
Use Manual Deploy in the Render Dashboard after the new commit passes CI.
Render currently uses its default TCP readiness check. The application HTTP
health endpoint and full smoke checks were verified separately after deployment.
The Blueprint below is available for reproducible deployments of another instance.

On December 2, 2026, live HTTP smoke checks passed. Browser checks verified OSM
tiles, phrase lookup, map clicks, and exact cell outlines in the detailed view.

## Render free web service

[Deploy to Render](https://render.com/deploy?repo=https://github.com/Harshit-2118/quasi-hex-project)

The repository's `render.yaml` creates one Docker web service on the Free plan
in Singapore. It uses `/api/health` for readiness and deploys updates after the
GitHub checks pass. No external database, persistent disk, secret, or API key is
required. The bundled SQLite file is a static dictionary, not a visitor database.

1. Sign in to Render and open the deployment link above.
2. Review the Blueprint. Keep the service on **Free** and choose a unique service
   name if the default name is unavailable.
3. Deploy and wait until Render reports that the service is live.
4. Run `python tools/smoke_demo.py https://YOUR-SERVICE.onrender.com --wait-seconds 180`.
5. In a browser, check that tiles load, click a map location, copy its phrase
   address into the lookup field, and open the detailed address grid. Test on
   mobile too. Add the actual verified URL to the README and GitHub About field.

Free services sleep after inactivity and need time to wake on the next visit.
See [Render's current Free plan limitations](https://render.com/docs/free).
The screenshots and walkthrough remain available while the demo wakes up.
The demo does not need a paid service. Do not add billing or upgrade just to run it.

The map requests tiles from OpenStreetMap and loads Leaflet from a CDN. Keep the
visible attribution and follow the [OSM tile policy](https://operations.osmfoundation.org/policies/tiles/).
Reverse geocoding remains disabled. The app has no GPS upload or persistent
tracking endpoint. Manual lookups are sent as URL parameters and may appear in
hosting access logs; use the public sample locations when demonstrating it.

## Docker verification

GitHub Actions builds the production Dockerfile and starts the resulting image
with a read-only application filesystem, a temporary `/tmp`, no Linux
capabilities, and UID/GID 10001. Two jobs test the default port 5000 and the
hosted-demo port 10000. Each checks readiness, map pages and assets, exact phrase
lookup, API cell geometry, invalid inputs, mixed batch rows, and the disabled
reverse-geocoding endpoint. The Docker HEALTHCHECK must report healthy.

To reproduce locally on a computer with Docker:

```bash
docker build --pull -t quasi-hex .
docker run -d --name quasi-hex --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges -e PORT=10000 -p 127.0.0.1:18080:10000 quasi-hex
python tools/smoke_demo.py http://127.0.0.1:18080
docker inspect --format '{{.State.Health.Status}}' quasi-hex
docker logs quasi-hex
docker rm -f quasi-hex
```

`PORT` defaults to 5000. The Gunicorn configuration and health probe both use it.
The HTTP smoke script verifies server behavior; it does not load remote tiles
or execute Leaflet. Browser verification is a separate step after deployment.
