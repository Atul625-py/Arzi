# Arzi in one container: builds the officer console and the citizen app, then runs the API that serves them.
#
#   docker compose up --build        then open http://localhost:8000/app, /console and /partner
#   Render: render.yaml builds this file; see docs/DEPLOY.md
#
# Status (9 Dec 2026, 03:40 IST): the image has NOT been built yet. The build workspace cannot reach Docker Hub, so the
# base images cannot be pulled there. Each step below was run by hand instead: npm ci and build of both apps from a
# clean copy of the zip, pip install on Python 3.12, and start-up as a non-root user with the code read-only, the
# data in a separate folder, PORT=10000 and the proxy settings below (see docs/DEPLOY.md, "What was tested").
# Build it once on a laptop or let Render build it, and update this note.

# ---- 1. The two web apps (Node is needed only to build them)
FROM node:22-slim AS web
WORKDIR /src
COPY frontend/console/package.json frontend/console/package-lock.json frontend/console/
COPY frontend/citizen/package.json frontend/citizen/package-lock.json frontend/citizen/
RUN cd frontend/console && npm ci --no-audit --no-fund && cd ../citizen && npm ci --no-audit --no-fund
COPY frontend/console frontend/console
COPY frontend/citizen frontend/citizen
RUN cd frontend/console && npm run build && cd ../citizen && npm run build

# ---- 2. The API (Python 3.12: the exact package versions Arzi was built and evaluated with)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /arzi
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend backend
COPY frontend/partner frontend/partner
COPY --from=web /src/frontend/console/dist frontend/console/dist
COPY --from=web /src/frontend/citizen/dist frontend/citizen/dist

# Everything Arzi writes (database, caches, and the vault and session keys when none is set) goes to /data.
# For anything beyond a demo, set ARZI_VAULT_KEY and ARZI_SESSION_SECRET instead of relying on the generated files.
RUN useradd --create-home --uid 10001 arzi && mkdir -p /data && chown arzi /data
ENV ARZI_DB_URL=sqlite:////data/arzi.db ARZI_CACHE_DIR=/data/cache
# PORT: the host's choice wins (Render sets 10000); 8000 otherwise.
# FORWARDED_ALLOW_IPS: behind a host's proxy every request arrives from the proxy, so uvicorn must take the visitor's
# address from X-Forwarded-For. Without it, all visitors share one rate limit (10 logins a minute for everyone).
ENV PORT=8000 FORWARDED_ALLOW_IPS=*
VOLUME /data
USER arzi
WORKDIR /arzi/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:%s/api/health' % os.environ.get('PORT', '8000'), timeout=4)"
CMD ["sh", "-c", "exec uvicorn arzi.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
