FROM python:3.12.10-slim@sha256:97983fa8cc88343512862c62307159a82261c3528dc025f79e5a3f7af43e50b4

# Target only installed packages with actionable HIGH/CRITICAL baseline findings.
RUN sed -i 's/http:/https:/g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update -o APT::Update::Error-Mode=any \
 && apt-get install -y --no-install-recommends --only-upgrade \
      apt=2.6.2 \
      bsdutils=1:2.38.1-5+deb12u4 \
      gpgv=2.2.40-1.1+deb12u2 \
      libapt-pkg6.0=2.6.2 \
      libblkid1=2.38.1-5+deb12u4 \
      libc-bin=2.36-9+deb12u15 \
      libc6=2.36-9+deb12u15 \
      libcap2=1:2.66-4+deb12u3+b1 \
      libgnutls30=3.7.9-2+deb12u7 \
      libgssapi-krb5-2=1.20.1-2+deb12u5 \
      libk5crypto3=1.20.1-2+deb12u5 \
      libkrb5-3=1.20.1-2+deb12u5 \
      libkrb5support0=1.20.1-2+deb12u5 \
      libmount1=2.38.1-5+deb12u4 \
      libpam-modules=1.5.2-6+deb12u3 \
      libpam-modules-bin=1.5.2-6+deb12u3 \
      libpam-runtime=1.5.2-6+deb12u3 \
      libpam0g=1.5.2-6+deb12u3 \
      libpcre2-8-0=10.42-1+deb12u2 \
      libsmartcols1=2.38.1-5+deb12u4 \
      libsqlite3-0=3.40.1-2+deb12u2 \
      libssl3=3.0.22-1~deb12u2 \
      libuuid1=2.38.1-5+deb12u4 \
      libzstd1=1.5.4+dfsg2-5+deb12u1 \
      login=1:4.13.1+dfsg1-0+deb12u1 \
      mount=2.38.1-5+deb12u4 \
      openssl=3.0.22-1~deb12u2 \
      passwd=1:4.13.1+dfsg1-0+deb12u1 \
      perl-base=5.36.0-7+deb12u4 \
      util-linux=2.38.1-5+deb12u4 \
      util-linux-extra=2.38.1-5+deb12u4 \
      zlib1g=1:1.2.13.dfsg-1+deb12u1 \
 && rm -rf /var/lib/apt/lists/*

ARG SOURCE_URL=git+file:///sams-shop
ARG SOURCE_REVISION=unknown
ARG VERSION=unknown

LABEL org.opencontainers.image.source="$SOURCE_URL" \
      org.opencontainers.image.title="Sam's Shop" \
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
