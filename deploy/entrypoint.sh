#!/bin/sh
set -eu

python manage.py migrate --noinput
python manage.py ensure_admin
exec python -m gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --workers "${WEB_CONCURRENCY:-1}" --timeout 120
