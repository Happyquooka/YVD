# syntax=docker/dockerfile:1.7
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential ffmpeg graphviz pkg-config \
       libcairo2-dev libpango1.0-dev libgdk-pixbuf-2.0-0 \
       libffi-dev fonts-dejavu-core fontconfig \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install --upgrade pip setuptools wheel \
    && python -m pip install .

COPY app/ ./app/
COPY config/ ./config/
COPY scripts/ ./scripts/

RUN mkdir -p /app/output /app/workspace \
    && useradd --create-home --uid 10001 yvd \
    && chown -R yvd:yvd /app

USER yvd
CMD ["python", "app/main.py"]
