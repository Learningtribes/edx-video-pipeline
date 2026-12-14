# C5 — Local VEDA stack (Python 3.13)

First runnable local VEDA environment. Wires **pipeline image A** and **worker image B** to local
MySQL 8 and RabbitMQ, and to the **shared devstack LocalStack S3**. This replaces the non-working
legacy `docker/` hub images (no Dockerfiles, disconnected services).

## What you get

| Service | Port | Notes |
| --- | --- | --- |
| `veda-web` | 8000 | gunicorn + migrate on start; **ffmpeg 4.2.1-static** (A29), because ingest and validation call `ffprobe` |
| `veda-encode` | — | Celery worker, **ffmpeg 4.2.1-static** (A29), `platform: linux/amd64` |
| MySQL 8 | 3307→3306 | empty schema; restore a C3 dump later for migration rehearsal |
| RabbitMQ | 5672, 15672 | user/pass `veda`/`veda` |

Optional profiles: `--profile ingest` / `--profile deliver`.

**S3 is not part of this stack.** One LocalStack is owned by the devstack and shared by every
module — VEDA, certificates, and platform video ingest. That is what stops the buckets from
drifting between stacks, and it means a file uploaded by one module is visible to the others.

## Shared S3 endpoint

Start it once from the devstack checkout:

```bash
docker compose -f docker/py313/localstack/docker-compose.yml up -d
```

| From | Endpoint |
| --- | --- |
| A host process (e.g. the VEDA venv on the host) | `http://127.0.0.1:4566` |
| A container on `dev313-network` | `http://localstack:4566` |
| A container on any other network | `http://host.docker.internal:4566` |

Credentials `test` / `test`, region `us-east-1`. Only S3 is enabled.

This stack's containers use the third form. No code change is needed: `control/s3_utils.py`
`s3_client()` does not pass `endpoint_url`, so botocore reads `AWS_ENDPOINT_URL_S3`.

### Do not

- **Do not hardcode `endpoint_url` in code.** Production relies on the environment variable; a
  hardcoded endpoint would send production traffic to a local container.
- **Do not create the buckets.** The devstack pre-creates `veda-upload`, `veda-hotstore`,
  `veda-deliverable`, `veda-images`, `veda-transcripts`, `platform-videos` and `certs`. That is
  why this stack no longer has an S3 init script.
- **Do not `down -v` the LocalStack project.** It holds the `certs` bucket for the certificates
  module.
- **Do not upgrade LocalStack to 4.x.** 4.x requires `LOCALSTACK_AUTH_TOKEN`; the image is pinned
  by digest to 3.8.
- **Do not change other modules' configuration** on the devstack network.

### Checksum note

The devstack README warns that boto3 1.34+ CRC32 checksums can be rejected by LocalStack 3.8.
Measured with this repo's `boto3==1.42.97`: 12 MB and 50 MB multipart uploads both succeed, with
no checksum error in the LocalStack log. So no `request_checksum_calculation='when_required'` is
needed. If `UploadPart` ever reports a checksum type mismatch, the fix belongs in exactly one
place:

```python
# control/s3_utils.py, s3_client()
boto3.client('s3', config=Config(request_checksum_calculation='when_required'), **kwargs)
```

Do not change the certificates side — the two boto3 clients are independent.

## Bucket layout

The local bucket names mirror the production layout, where the platform's ingest bucket and
VEDA's own buckets are separate things:

| Config key | Local bucket | Production counterpart | Who writes |
| --- | --- | --- | --- |
| `edx_s3_ingest_bucket` | `platform-videos` | `lt-<tenant>-videos` | the platform; VEDA polls and picks up |
| `edx_s3_endpoint_bucket` | `veda-deliverable` | `lt-<tenant>-veda` | VEDA, after encoding |
| `edx_s3_endpoint_url` | `http://host.docker.internal:4566/veda-deliverable` (LocalStack) | unset, so the public `https://<bucket>.s3.amazonaws.com` URL is used | VEDA, deliverable URL validated after upload |
| `veda_upload_bucket` | `veda-upload` | `lt-<tenant>-veda` | VEDA's own about-page upload |
| `veda_s3_hotstore_bucket` | `veda-hotstore` | `lt-<tenant>-veda` | VEDA |
| `veda_deliverable_bucket` | `veda-deliverable` | `lt-<tenant>-veda` | VEDA |
| `aws_video_images_bucket` | `veda-images` | `lt-<tenant>-videos` | VEDA (thumbnails) |
| `aws_video_transcripts_bucket` | `veda-transcripts` | `lt-<tenant>-videos` | VEDA (captions) |

In production three role keys collapse onto one bucket and four collapse onto another. Locally they
are spelled out as separate buckets so a test can tell which role wrote an object. The ingest
bucket stays distinct from VEDA's own, matching production.

`s3_base_url` is only used to build a video URL handed to the external transcription vendors
(3Play, Cielo24) so they can fetch the file. It is not used by any local test path.

## Prerequisites

- Docker Compose v2
- Sibling checkouts:
  - `edx-video-pipeline` (this repo, branch `py3-master`)
  - `edx-video-worker` (branch `py3-master`)
  - `devstack` (owns the shared LocalStack)
- On Apple Silicon, encode builds under qemu/`linux/amd64` so the production ffmpeg artefact can be used
- Prefetch the A29 ffmpeg pin once. Both images consume it: the worker image reads it from its own
  repo, the pipeline image reads a copy placed in this repo.

```bash
"${WORKER_REPO}/docker/fetch-ffmpeg.sh"
cp "${WORKER_REPO}/docker/vendor/ffmpeg-4.2.1-amd64-static.tar.xz" "${PIPELINE_REPO}/docker/vendor/"
```

The copy is gitignored. If it is absent the pipeline image falls back to downloading the same URL and
still refuses to build on a checksum mismatch, so a missing file only costs a download, never a
different binary.

## Bring-up

```bash
cd docker/py313
export PIPELINE_REPO="$(cd ../.. && pwd)"
export WORKER_REPO="$(cd ../../../edx-video-worker && pwd)"
chmod +x entrypoint-web.sh smoke.sh
./smoke.sh
```

`smoke.sh` verifies the shared LocalStack is reachable and that the expected buckets exist, but it
never creates or deletes a bucket.

Or manually:

```bash
docker compose up --build -d
docker compose logs -f veda-web
```

Open:

- Admin: http://localhost:8000/admin/
- LocalStack health: http://127.0.0.1:4566/_localstack/health
- RabbitMQ: http://localhost:15672/

## Seed data

`veda-web` runs `seed_local.py` after `migrate` (set `VEDA_SEED_LOCAL=0` to skip). A new database
has no encode profiles, so without it ingest finds nothing to encode and marks every video
`Complete`. It does what production's `veda_web_frontend` role does — `loaddata encodes` and
`create_oauth_client` for the encode worker's REST client — and then switches the `hls` profile
off (plan D-G). It is idempotent.

## Contract checks (plan step 8a)

Queue routing and S3 need no platform. With LocalStack up and the stack started with both profiles:

```bash
docker compose --profile ingest --profile deliver up -d
./contract/run_8a.sh
```

- `contract/queue_routing.py` (host, stdlib) publishes through each repository's real publisher
  code and reads the broker and the consumers' logs: which queue each consumer reads, that a
  `worker_encode` task reaches only the encode worker and a `supervisor_deliver` task only the
  deliver consumer, that task names match in both repositories, and that nothing is left unacked.
  With `docker-compose.lms.yml` the encode/deliver containers sit on two networks; the contract
  matches RabbitMQ `peer_host` against **any** container IPv4, not a concatenated inspect string.
- `contract/s3_contract.py` (piped into `veda-web`) uploads real mp4s with Studio's metadata keys,
  runs the real discovery/ingest/hotstore code against LocalStack, and checks metadata lookup
  (lower and mixed case), the processed/rejected moves, the hotstore object, ffprobe-derived
  duration, the queued status and SigV4 on the configured region. Only the VAL client is replaced.

The runner stops `veda-ingest` while it runs, because the daemon polls the same prefix.

## Configuration

- Django: `VEDA.settings.docker` (MySQL from env)
- Ops YAML: `instance_config.yaml` mounted at `/edx/etc/veda/instance_config.yaml`
- S3: `AWS_ENDPOINT_URL_S3=http://host.docker.internal:4566` (botocore 1.42.97 — no code change, C4)

`edx_s3_processed_prefix` / `edx_s3_rejected_prefix` are normally inherited from
`static_config.yaml` (`prod-edx/processed/`, `prod-edx/rejected/`), and are left to that default
here so the local layout matches production rather than inventing a different one.

`encode_dict` and `val_profile_dict` are also left to `static_config.yaml`. `get_config` replaces
whole keys from the instance file, so a shortened local copy would hide profiles such as
`override` / `audio_mp3` / `youtube` / `review` and diverge from an instance that does not override
those maps.

`val_video_images_url` must be the edxval update route ending in
`/api/val/v0/videos/video-images/update/` (trailing slash). The shorter
`…/videos/video-images` path does not accept POST.

Compose bind-mounts (avoid qemu rebuilds of the amd64 encode image): `worker.sh`,
`video_worker/celeryapp.py`, `chunkey/`, `video_worker/video_images.py` into encode; and
`control/veda_deliver.py` into deliver. HLS deliver records playlist `Content-Length` via HEAD on
`edx_s3_endpoint_url` (reachable from containers); `edx_cloudfront_prefix` is often `127.0.0.1`
and is for browser URLs only.

**HLS note (D-G stays off in seed):** the pinned ffmpeg 4.2.1-static `ffprobe` can SIGSEGV on
MPEG-TS segments. The chunker keeps `.ts` files when `ffprobe_ok` is false so a temporary local
activation still uploads playable segments; production leaves `hls` inactive.

## VAL / LMS (plan step 8b)

`manage.py check` / migrate / S3 / RabbitMQ / ffmpeg do **not** require an LMS. Anything that calls VAL does: the
token request (`/oauth2/access_token`, `token_type=jwt`) and the VAL write (`/api/val/v0/videos`).

**What the LMS needs (data only, no platform code, no `JWT_ISSUERS` entry):** an OAuth Application with
`client_id`/`client_secret` equal to `val_client_id`/`val_secret_key` (password grant), and a user equal to
`val_username`/`val_password` holding the `edxval` model permissions. edxval authenticates with
`JwtAuthentication`, which reads only `Authorization: JWT <token>`; a `Bearer` header is treated as no credentials.

**Reaching the LMS from the containers.** A py313 LMS accepts only the Host headers in its `ALLOWED_HOSTS`
(`localhost`, `127.0.0.1`, `lms`, `cms` and its own container name), so `host.docker.internal` is answered with a
bare 400. Join the VEDA containers to the LMS run's network and use the LMS container name, as the discovery,
XQueue and certificates sidecars do:

```bash
export VEDA_LMS_NETWORK=veda8b-network            # <run>-network
export VEDA_LMS_BASE=http://veda8b-runtime:18000  # <run>-runtime; 18000 is the port inside the container
sed "s#http://host.docker.internal:18000#$VEDA_LMS_BASE#g" instance_config.yaml > instance_config.lms.yaml
docker compose -f docker-compose.yml -f docker-compose.lms.yml up -d
```

Without these files the stack behaves exactly as before.

```bash
python3 contract/val_contract.py http://localhost:18100   # host: what the LMS accepts (8 checks)
docker exec -i veda-py313-veda-web-1 python - < contract/val_from_veda.py   # container: VEDA's own VALAPICall (5 checks)
```

## C3 dump (later)

Empty MySQL is enough to prove C5. For migration rehearsal (§7.6 item 5 / C3):

1. Obtain a full `mysqldump` of `learning-myacademy_veda`
2. Load into the `mysql` service
3. Re-run `migrate` and the §12.2 ladder

Name the artefact after the tenant too: four regional tenants share that database name (§9.4.1).

## Tear down

```bash
docker compose down -v            # this stack only; leaves the shared LocalStack data intact
```
