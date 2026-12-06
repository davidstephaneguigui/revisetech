#!/bin/sh
set -eu

case "${SECRET_KEY:-}" in
    ""|"replace-with-a-random-secret")
        echo "SECRET_KEY is missing or still the example value" >&2
        exit 1
        ;;
esac

# An explicit command (a one-off migration, a shell) runs as-is.
if [ "$#" -gt 0 ]; then
    exec "$@"
fi

if [ "${WAIT_FOR_DB:-1}" = "1" ]; then
    python /usr/local/bin/wait_for_db.py
fi

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    python manage.py migrate --noinput
fi

exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout "${GUNICORN_TIMEOUT:-60}" \
    --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
    --access-logfile - \
    --error-logfile -
