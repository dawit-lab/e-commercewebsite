#!/usr/bin/env bash
set -euo pipefail

# Build static assets (WhiteNoise serves these in production).
python manage.py collectstatic --noinput
