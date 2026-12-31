#!/usr/bin/env bash
set -euo pipefail

# Idempotent: migrate, seed catalogue/products, create admin & apply IP blocks.
python manage.py bootstrap

exec gunicorn negadewbsite.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --access-logfile - \
  --error-logfile -
