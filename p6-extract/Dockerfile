# p6-extract: FastAPI + MPXJ, which runs in a Java VM (JPype). Built by deploy/docker-compose.yml.
# Python 3.11 on Debian, with the Java 21 runtime copied from the Eclipse Temurin image.
FROM eclipse-temurin:21-jre AS java

FROM python:3.11-slim-bookworm
ENV JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/java/openjdk/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SCHEDULE_STORAGE_DIR=/data/storage
COPY --from=java /opt/java/openjdk /opt/java/openjdk

WORKDIR /app
COPY requirements.txt .
# Long timeout and retries: PyPI downloads can be slow.
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r requirements.txt
COPY app ./app

# Run as a normal user. /data/storage is a named volume; it takes this folder's owner when it is new.
RUN useradd --system --uid 10001 --home-dir /app app \
    && mkdir -p /data/storage && chown app:app /data/storage
USER app

EXPOSE 8000
# One worker: the Java VM can start only once per process. Caddy serves this app under
# /schedule-api and strips that prefix; --root-path only makes /schedule-api/docs find its files.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--root-path", "/schedule-api"]
