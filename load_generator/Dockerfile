FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY load_generator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY load_generator/generator.py /app/generator.py

RUN groupadd -g 10002 loadgen \
    && useradd -u 10002 -g 10002 -m -s /usr/sbin/nologin loadgen \
    && chown -R 10002:10002 /app

USER loadgen
EXPOSE 9101

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=2 \
    CMD curl -fsS http://127.0.0.1:9101/metrics >/dev/null || exit 1

ENTRYPOINT ["python", "/app/generator.py"]
