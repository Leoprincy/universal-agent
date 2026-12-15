# UGA backend + worker image (API and worker share this image).
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY alembic.ini ./
COPY app/database/migrations ./app/database/migrations

RUN pip install --upgrade pip && pip install .

# Run as non-root.
RUN useradd --create-home --uid 10001 uga
USER uga

EXPOSE 8000

# Default: API server. Worker overrides command in compose:
#   python -m app.workers
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
