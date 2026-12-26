FROM python:3.12.10-slim@sha256:97983fa8cc88343512862c62307159a82261c3528dc025f79e5a3f7af43e50b4

ARG SOURCE_REVISION=unknown
ARG VERSION=unknown

LABEL org.opencontainers.image.title="Sam's Shop" \
      org.opencontainers.image.description="Small Flask e-commerce application" \
      org.opencontainers.image.revision="$SOURCE_REVISION" \
      org.opencontainers.image.version="$VERSION"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --requirement requirements.txt

COPY app.py ./app.py
COPY config.py ./config.py
COPY database.py ./database.py
COPY cache.py ./cache.py
COPY state_store.py ./state_store.py
COPY init_db.py ./init_db.py
COPY gunicorn_start.py ./gunicorn_start.py
COPY static ./static
COPY templates ./templates
COPY celery_app.py ./celery_app.py
COPY tasks.py ./tasks.py
COPY dispatcher.py admin.py events.py gunicorn_conf.py alembic.ini ./
COPY migrations ./migrations

RUN addgroup --system appgroup && adduser --system --ingroup appgroup --home /app appuser \
    && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8080

CMD ["python", "gunicorn_start.py"]
