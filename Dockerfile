FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# git is required at runtime for repository inspection and public URL cloning
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --upgrade pip && pip install .

# Default directories when no volume is mounted
RUN mkdir -p /app/data /app/models

EXPOSE 8000

CMD ["sh", "-c", "uvicorn impactmind.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
