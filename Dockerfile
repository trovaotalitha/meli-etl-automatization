FROM python:3.11-slim

LABEL maintainer="Talitha Trovão"
LABEL version="1.0.0"
LABEL description="Pipeline ETL Automatizado Mercado Livre (MLA) -> BigQuery"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    GOOGLE_APPLICATION_CREDENTIALS=/app/secrets/gcp-key.json

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY src/ ./src/
COPY config/ ./config/

RUN mkdir -p /app/secrets \
    && useradd --create-home --shell /bin/bash app \
    && chown -R app:app /app

USER app

CMD ["python", "main.py"]