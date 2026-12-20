# syntax=docker/dockerfile:1

# ---- uv binary ----
FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

# ---- build stage: resolve and install dependencies into /app/.venv ----
FROM python:3.12-slim-bookworm AS builder
COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
# Noise suppression (app/pipeline/denoise.py) uses only the compiled RNNoise library in this
# wheel; --no-deps skips its plotting/audio-file extras (matplotlib etc.), which are not needed.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python /app/.venv/bin/python --no-deps pyrnnoise==0.4.6

# ---- runtime stage: no uv, no build cache, non-root user ----
FROM python:3.12-slim-bookworm AS runtime

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --no-create-home app

WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app app ./app
# Recordings and knowledge files (a named volume is mounted here; it takes this owner).
RUN mkdir -p /app/data/storage && chown -R app:app /app/data

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# One worker: the live audio loop for each call stays in this one process.
# X-Forwarded-For is trusted only from the proxy in front of the app (ngrok through the Docker
# gateway, or Caddy on the Docker network). With "*" a client could send its own
# X-Forwarded-For and appear as any IP: that bypassed the dashboard's login rate limit.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1,172.16.0.0/12"]
