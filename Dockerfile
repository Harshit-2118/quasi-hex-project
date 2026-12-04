FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5000

# Install Python dependencies first (cached layer).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code, templates, static assets and PWA files.
COPY app.py quasi_hex_grid.py quasi_hex_cli.py quasi_hex_dwell.py phrase_names.py config.yaml gunicorn.conf.py runtime_evidence.py ./
COPY compound_names.py compound_words_v2.txt ./
COPY generate_names.py quirky_bases.txt ./
COPY templates/ templates/
COPY static/ static/
COPY manifest.json service-worker.js ./

# Pre-built dictionary (regenerate inside the container only if you
# customize quirky_bases.txt:  python generate_names.py --force)
COPY quasi_hex_names.db ./

EXPOSE 5000

# The dictionary is bundled and read-only; the server needs no root privileges.
USER 10001:10001

# Container-level healthcheck against the app's own health endpoint.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '5000') + '/api/health', timeout=3)"

# Production WSGI server (2 workers is plenty; the grid is read-only).
CMD ["gunicorn", "--config", "gunicorn.conf.py", "app:app"]
