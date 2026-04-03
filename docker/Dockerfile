# ============================================
# Stage 1: Frontend build
# ============================================
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ============================================
# Stage 2: Python app
# ============================================
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Install dependencies
COPY pyproject.toml uv.lock ./
RUN uv export --no-hashes --no-dev --extra web --no-emit-project > requirements.txt \
    && pip install --no-cache-dir -r requirements.txt \
    && rm requirements.txt

# Copy application code
COPY src/ ./src/
COPY server/ ./server/
COPY config.yaml ./

# Copy frontend build
COPY --from=frontend-builder /frontend/dist ./frontend/dist

# Create data directories (will be overridden by volume mounts)
RUN mkdir -p data enriched_cache ocr_cache tu_cache output requirements passports

EXPOSE 8000

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000"]