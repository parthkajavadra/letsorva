#!/bin/sh
# Starts the web server. Runs on every release.
set -e
python manage.py migrate --noinput
python manage.py createcachetable
exec gunicorn letsorva.wsgi --bind 0.0.0.0:8000 --workers 3 --timeout 60 --access-logfile - --no-control-socket
