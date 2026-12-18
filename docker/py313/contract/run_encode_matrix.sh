#!/usr/bin/env bash
# Full encode matrix (non-retired profiles). Needs ingest/encode/deliver + LMS (8b).
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose --profile ingest --profile deliver up -d
docker exec -i veda-py313-veda-web-1 python - < contract/encode_matrix_contract.py