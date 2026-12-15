# ai-gateway: FastAPI. Built by deploy/docker-compose.yml.
FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
# Long timeout and retries: PyPI downloads can be slow.
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r requirements.txt
COPY app ./app
COPY db ./db

RUN useradd --system --uid 10001 --home-dir /app app
USER app

EXPOSE 8100
# Settings come from the environment (there is no .env in the image). On every start: create or
# update the schema and demo data (init-db is safe to run twice), then serve. Caddy serves this app
# under /ai-api and strips that prefix; --root-path only makes /ai-api/docs find its files.
CMD ["sh", "-c", "python -m app.cli init-db && exec uvicorn app.main:app --host 0.0.0.0 --port 8100 --root-path /ai-api"]
