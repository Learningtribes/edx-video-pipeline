# C5 — Local VEDA stack (Python 3.13)

First runnable local VEDA environment. Wires **pipeline image A** and **worker image B** to local MySQL 8, RabbitMQ, and LocalStack S3. This replaces the non-working legacy `docker/` hub images (no Dockerfiles, disconnected services).

## What you get

| Service | Port | Notes |
| --- | --- | --- |
| `veda-web` | 8000 | gunicorn + migrate on start |
| `veda-encode` | — | Celery worker, **ffmpeg 4.2.1-static** (A29), `platform: linux/amd64` |
| MySQL 8 | 3307→3306 | empty schema; restore a C3 dump later for migration rehearsal |
| RabbitMQ | 5672, 15672 | user/pass `veda`/`veda` |
| LocalStack S3 | 9000→4566 | access key `test`/`test`; buckets created by `s3-init.sh` |

Optional profiles: `--profile ingest` / `--profile deliver`.

### Why LocalStack instead of MinIO

`minio/minio` and `minio/mc` were removed from Docker Hub (2026-09). Quay still hosts historical tags, but some networks return unauthorized for `quay.io/minio/*`. C5's contract is **S3 via `AWS_ENDPOINT_URL_S3`** (C4) — LocalStack satisfies that without code changes. Swap the `localstack` service for a reachable MinIO image later if desired.

## Prerequisites

- Docker Compose v2
- Sibling checkouts:
  - `edx-video-pipeline` (this repo, branch `py3-master`)
  - `edx-video-worker` (branch `py3-master`)
- On Apple Silicon, encode builds under qemu/`linux/amd64` so the production ffmpeg artefact can be used
- Prefetch the A29 ffmpeg pin once (smoke does this automatically):

```bash
"${WORKER_REPO}/docker/fetch-ffmpeg.sh"
```

## Bring-up

```bash
cd docker/py313
export PIPELINE_REPO="$(cd ../.. && pwd)"
export WORKER_REPO="$(cd ../../../edx-video-worker && pwd)"
chmod +x s3-init.sh entrypoint-web.sh smoke.sh
./smoke.sh
```

Or manually:

```bash
docker compose up --build -d
docker compose logs -f veda-web
```

Open:

- Admin: http://localhost:8000/admin/
- LocalStack health: http://localhost:9000/_localstack/health
- RabbitMQ: http://localhost:15672/

## Configuration

- Django: `VEDA.settings.docker` (MySQL from env)
- Ops YAML: `instance_config.yaml` mounted at `/edx/etc/veda/instance_config.yaml`
- S3: `AWS_ENDPOINT_URL_S3=http://localstack:4566` (botocore 1.42.97 — no code change, C4)

## VAL / LMS

`instance_config.yaml` points VAL URLs at `host.docker.internal:18000`.  
`manage.py check` / migrate / S3 / RabbitMQ / ffmpeg do **not** require LMS. End-to-end Studio upload and VAL JWT (A24/B6) need a running local LMS with `edxval` and the VEDA client in `JWT_ISSUERS`.

## C3 dump (later)

Empty MySQL is enough to prove C5. For migration rehearsal (§7.6 item 5 / C3):

1. Obtain a full `mysqldump` of `learning-myacademy_veda`
2. Load into the `mysql` service
3. Re-run `migrate` and the §12.2 ladder

## Tear down

```bash
docker compose down -v
```
