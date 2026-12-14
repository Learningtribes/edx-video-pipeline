#!/usr/bin/env bash
# Step 8a contracts: queue routing and S3. Needs no platform.
# Prerequisites: shared LocalStack up, and
#   docker compose --profile ingest --profile deliver up -d
set -euo pipefail

cd "$(dirname "$0")/.."
export PIPELINE_REPO="${PIPELINE_REPO:-$(cd ../.. && pwd)}"
export WORKER_REPO="${WORKER_REPO:-$(cd ../../../edx-video-worker && pwd)}"

# The ingest daemon polls the same bucket prefix the S3 contract writes to.
trap 'docker compose --profile ingest start veda-ingest >/dev/null' EXIT
docker compose --profile ingest stop veda-ingest >/dev/null

docker exec -i veda-py313-veda-web-1 python - < contract/s3_contract.py
python3 contract/queue_routing.py
