FROM --platform=linux/amd64 python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend/django_backend
COPY backend/django_backend/requirements.txt /tmp/requirements.txt
COPY backend/ml/models/python_environment.txt /tmp/python-constraints.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install --constraint /tmp/python-constraints.txt -r /tmp/requirements.txt

COPY backend/django_backend/ /app/backend/django_backend/
COPY backend/ml/ /app/backend/ml/
COPY backend/rl/ /app/backend/rl/
COPY release-manifest.json /app/release-manifest.json
COPY entrypoint.sh /usr/local/bin/insurex-entrypoint
RUN chmod 0755 /usr/local/bin/insurex-entrypoint \
    && DEBUG=False SECRET_KEY=build-only-key FIELD_ENCRYPTION_KEY=build-only-field-key python manage.py collectstatic --noinput

EXPOSE 10000
CMD ["/usr/local/bin/insurex-entrypoint"]
