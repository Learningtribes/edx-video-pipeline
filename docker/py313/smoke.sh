#!/usr/bin/env bash
# C5 smoke: bring the stack up and prove web migrate + check, S3 reachability, ffmpeg.
#
# S3 is a shared devstack service, not part of this stack. Start it first:
#   docker compose -f <devstack>/docker/py313/localstack/docker-compose.yml up -d
# This script verifies reachability and the expected buckets, and never creates or drops one.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export PIPELINE_REPO="${PIPELINE_REPO:-$(cd ../.. && pwd)}"
export WORKER_REPO="${WORKER_REPO:-$(cd ../../../edx-video-worker && pwd)}"

echo "PIPELINE_REPO=${PIPELINE_REPO}"
echo "WORKER_REPO=${WORKER_REPO}"

chmod +x entrypoint-web.sh

# Prefetch A29 ffmpeg pin into the worker tree (avoids flaky downloads under qemu).
if [[ -x "${WORKER_REPO}/docker/fetch-ffmpeg.sh" ]]; then
  "${WORKER_REPO}/docker/fetch-ffmpeg.sh" || true
fi

echo "checking the shared devstack LocalStack at 127.0.0.1:4566..."
for i in $(seq 1 20); do
  if curl -fsS "http://127.0.0.1:4566/_localstack/health" 2>/dev/null \
       | grep -Eq '"s3":[[:space:]]*"(available|running)"'; then
    echo "shared LocalStack S3 is ready"
    break
  fi
  sleep 2
  if [[ "$i" -eq 20 ]]; then
    echo "shared LocalStack is not reachable. Start it from the devstack checkout:"
    echo "  docker compose -f docker/py313/localstack/docker-compose.yml up -d"
    exit 1
  fi
done

docker compose up --build -d mysql rabbitmq
docker compose up --build -d veda-web veda-encode

echo "waiting for veda-web..."
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:8000/heartbeat/" >/dev/null 2>&1; then
    echo "veda-web is responding"
    break
  fi
  sleep 3
  if [[ "$i" -eq 60 ]]; then
    echo "veda-web did not become ready; logs:"
    docker compose logs --tail=80 veda-web
    exit 1
  fi
done

echo "container check (migrate already ran in entrypoint):"
docker compose exec -T veda-web python manage.py check

echo "S3 from inside veda-web (proves code path + endpoint; writes nothing):"
docker compose exec -T veda-web python - <<'PY'
import os
from control.s3_utils import s3_client

print("AWS_ENDPOINT_URL_S3 =", os.environ.get("AWS_ENDPOINT_URL_S3"))
c = s3_client()
print("resolved endpoint   =", c.meta.endpoint_url)
names = sorted(b["Name"] for b in c.list_buckets()["Buckets"])
print("all buckets         =", names)
veda = [n for n in names if n.startswith("veda-")]
print("veda-* buckets      =", veda)
expected = ["veda-deliverable", "veda-hotstore", "veda-images",
            "veda-transcripts", "veda-upload"]
missing = [e for e in expected if e not in veda]
if missing:
    raise SystemExit("missing veda buckets: %s" % missing)
if "platform-videos" not in names:
    raise SystemExit("platform-videos bucket missing")
print("all five veda-* buckets and platform-videos are present")
PY

echo "ffmpeg pin inside encode worker:"
docker compose exec -T veda-encode ffmpeg -version | head -1

echo "C5 smoke OK"
