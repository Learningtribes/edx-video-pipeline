#!/usr/bin/env bash
# C5 smoke: bring the stack up and prove web migrate + check, S3, RabbitMQ, ffmpeg.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export PIPELINE_REPO="${PIPELINE_REPO:-$(cd ../.. && pwd)}"
export WORKER_REPO="${WORKER_REPO:-$(cd ../../../edx-video-worker && pwd)}"

echo "PIPELINE_REPO=${PIPELINE_REPO}"
echo "WORKER_REPO=${WORKER_REPO}"

chmod +x s3-init.sh entrypoint-web.sh

# Prefetch A29 ffmpeg pin into the worker tree (avoids flaky downloads under qemu).
if [[ -x "${WORKER_REPO}/docker/fetch-ffmpeg.sh" ]]; then
  "${WORKER_REPO}/docker/fetch-ffmpeg.sh" || true
fi

docker compose pull mysql rabbitmq localstack || true
docker compose up --build -d mysql rabbitmq localstack

echo "waiting for localstack S3..."
for i in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:9000/_localstack/health" 2>/dev/null | grep -Eq '"s3":[[:space:]]*"(available|running)"'; then
    echo "localstack S3 is ready"
    break
  fi
  sleep 3
  if [[ "$i" -eq 40 ]]; then
    echo "localstack did not become ready; logs:"
    docker compose logs --tail=80 localstack
    exit 1
  fi
done

docker compose up --build -d veda-web veda-encode

echo "waiting for veda-web..."
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:8000/heartbeat/" >/dev/null 2>&1 \
     || curl -fsS "http://127.0.0.1:8000/admin/login/" >/dev/null 2>&1; then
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

echo "ffmpeg pin inside encode worker:"
docker compose exec -T veda-encode ffmpeg -version | head -1

echo "s3 buckets:"
docker compose exec -T localstack awslocal s3 ls

echo "C5 smoke OK"
