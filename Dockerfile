# QuickNote: one container that serves the billing app and its API.
#   docker build -t quicknote .
#   docker run -p 8000:8000 -v quicknote-data:/data --env-file backend/.env quicknote

# 1. Build the React frontend.
FROM node:20-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2. Python runtime.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FRONTEND_DIST=/app/frontend/dist \
    DATABASE_URL=sqlite:////data/quicknote.sqlite3

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

COPY backend/ ./
COPY --from=frontend /app/frontend/dist /app/frontend/dist

# Run as an unprivileged user; /data holds the SQLite file when DATABASE_URL is not PostgreSQL.
RUN useradd --system --uid 10001 quicknote \
    && mkdir -p /data && chown quicknote /data
USER quicknote
VOLUME ["/data"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/api/health', timeout=4)"

# --proxy-headers: hosts put a TLS proxy in front; trust it for the client address.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
