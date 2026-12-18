#!/bin/bash
# Wait for MySQL, migrate, then exec the container command (gunicorn by default).
set -euo pipefail

MYSQL_HOST="${MYSQL_HOST:-mysql}"
MYSQL_PORT="${MYSQL_PORT:-3306}"

# Writable dirs for the non-root veda user (control_env.mkdir WORK_DIRECTORY).
mkdir -p "${VEDA_LOG_DIR:-/edx/var/veda}" /edx/var/veda/working

echo "waiting for mysql at ${MYSQL_HOST}:${MYSQL_PORT}..."
python - <<'PY'
import os, socket, time
host = os.environ.get("MYSQL_HOST", "mysql")
port = int(os.environ.get("MYSQL_PORT", "3306"))
deadline = time.time() + 120
while time.time() < deadline:
    try:
        with socket.create_connection((host, port), timeout=2):
            print("mysql is accepting connections")
            break
    except OSError:
        time.sleep(2)
else:
    raise SystemExit(f"mysql not reachable at {host}:{port}")
PY

if [[ "${VEDA_RUN_MIGRATE:-1}" == "1" ]]; then
  echo "running migrate..."
  python manage.py migrate --noinput
fi

if [[ "${VEDA_SEED_LOCAL:-1}" == "1" ]]; then
  python docker/py313/seed_local.py
fi

echo "django check..."
python manage.py check

# urls.py serves STATIC_ROOT, not the template tree. Without this, css/js/img 404.
echo "collecting static..."
python manage.py collectstatic --noinput

exec "$@"
