# Arzi in one container: builds the officer console and the citizen app, then runs the API that serves them.
#
#   docker compose up --build        then open http://localhost:8000/app, /console and /partner
#
# Status (8 Dec 2026): written at the hackathon. The image has NOT been built yet: the build workspace has the
# Docker client but no Docker daemon. Each step below was run by hand there instead (npm ci and build of both apps,
# pip install on Python 3.12, start-up with the database and cache in a separate folder). Build it once on a laptop
# before relying on it, and update this note.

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

# Everything Arzi writes (database, caches, the development vault key) goes to /data, a volume.
# In any real deployment set ARZI_VAULT_KEY and ARZI_OFFICER_TOKEN instead of relying on the defaults.
RUN useradd --create-home --uid 10001 arzi && mkdir -p /data && chown arzi /data
ENV ARZI_DB_URL=sqlite:////data/arzi.db ARZI_CACHE_DIR=/data/cache
VOLUME /data
USER arzi
WORKDIR /arzi/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=4)"
CMD ["uvicorn", "arzi.api:app", "--host", "0.0.0.0", "--port", "8000"]
