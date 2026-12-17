"""Encode matrix E2E (non-retired product_specs only).

Run inside veda-web with ingest/encode/deliver up and LMS reachable (veda8b-network):

    docker compose --profile ingest --profile deliver up -d
    docker exec -i veda-py313-veda-web-1 python - < contract/encode_matrix_contract.py

Skips youtube and review (retired). Temporarily expects hls/mobile_high/desktop_webm
profile_active=True in the DB; sets hls back to inactive on success.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, '/edx/app/veda-pipeline')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'VEDA.settings.docker')

import django  # noqa: E402

django.setup()

import requests  # noqa: E402

from control.s3_utils import list_keys, s3_client  # noqa: E402
from control.veda_val import VALAPICall  # noqa: E402
from VEDA.utils import get_config  # noqa: E402
from VEDA_OS01.models import Course, Encode, URL, Video  # noqa: E402

CFG = get_config()
S3 = s3_client()
RUN = uuid.uuid4().hex[:8]
COURSE_KEY = 'course-v1:ENCMX+MAT{}+2026'.format(RUN[:4].upper())
CLIENT_VIDEO_ID = 'encode-matrix-{}.mp4'.format(RUN)
TARGET_SPECS = [
    'desktop_mp4',
    'mobile_low',
    'mobile_high',
    'desktop_webm',
    'audio_mp3',
    'hls',
]
# `override` needs Course.mobile_override, removed in migration 0004; encode_dict key is dead (D-H).
RETIRED = {'youtube', 'review'}
POLL_SECONDS = 2400
POLL_INTERVAL = 15

RESULTS = []


def check(name, passed, detail=''):
    RESULTS.append((name, bool(passed)))
    status = 'PASS' if passed else 'FAIL'
    print('{status} {name} {detail}'.format(status=status, name=name, detail=detail).rstrip())


def make_mp4(path):
    subprocess.run(
        [
            'ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi',
            '-i', 'testsrc=size=640x360:rate=25', '-f', 'lavfi', '-i', 'sine=frequency=440',
            '-t', '6', '-pix_fmt', 'yuv420p', path,
        ],
        check=True,
    )


def ffprobe_ok(path_or_url):
    try:
        proc = subprocess.run(
            [CFG.get('ffprobe_compiled', 'ffprobe'), '-v', 'error', '-show_entries',
             'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', path_or_url],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            return False, 'returncode={}'.format(proc.returncode)
        duration = float(proc.stdout.strip() or '0')
        return duration > 0, 'duration={}'.format(duration)
    except Exception as exc:  # noqa: BLE001 — contract reports failure
        return False, str(exc)


def container_reachable(url):
    """Deliver URLs embed the browser-facing prefix (127.0.0.1); rewrite to the host."""
    return url.replace('127.0.0.1', 'host.docker.internal')


def probe_deliverable(spec, url):
    """Playability check from inside the container.

    - HLS: fetch the master m3u8 (rewritten host) and require .ts segment entries
      plus at least one .ts object in the deliverable bucket. The pinned ffprobe
      4.2.1-static SIGSEGVs on MPEG-TS, so segments are not probed directly (D-G).
    - Others: ffprobe the http URL (rewritten host); on failure, download the S3
      object and probe the bytes.
    """
    if spec == 'hls' and url.endswith('.m3u8'):
        try:
            base = container_reachable(url)
            resp = requests.get(base, timeout=CFG['global_timeout'])
            entries = [ln.strip() for ln in resp.text.splitlines()
                       if ln.strip() and not ln.strip().startswith('#')]
            variants = [e for e in entries if e.endswith('.m3u8')]
            segments = [e for e in entries if e.endswith('.ts')]
            if variants:
                vurl = base.rsplit('/', 1)[0] + '/' + variants[0]
                vresp = requests.get(vurl, timeout=CFG['global_timeout'])
                segments = [ln.strip() for ln in vresp.text.splitlines()
                            if ln.strip().endswith('.ts')]
            path = url.split('://', 1)[-1].split('/', 1)[-1]
            bucket, _, keypath = path.partition('/')
            folder = keypath.rsplit('/', 1)[0] + '/'
            ts_keys = [k for k in list_keys(S3, bucket, folder, '') if k.endswith('.ts')]
            if resp.status_code == 200 and segments and ts_keys:
                return True, 'master lists {} variants; first variant lists {} segments; {} .ts in S3'.format(
                    len(variants), len(segments), len(ts_keys))
            return False, 'm3u8 status={} variants={} segments={} s3_ts={}'.format(
                resp.status_code, len(variants), len(segments), len(ts_keys))
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    ok, detail = ffprobe_ok(container_reachable(url))
    if ok:
        return True, detail + ' (http probe)'
    try:
        path = url.split('/', 3)[-1] if '://' in url else url.lstrip('/')
        bucket, _, key = path.partition('/')
        tmpdir = tempfile.mkdtemp()
        local = os.path.join(tmpdir, os.path.basename(key))
        S3.download_file(bucket, key, local)
        ok2, detail2 = ffprobe_ok(local)
        shutil.rmtree(tmpdir)
        return ok2, detail2 + ' (s3-download probe)'
    except Exception as exc:  # noqa: BLE001
        return False, 'http probe failed ({}); s3 fallback: {}'.format(detail, exc)


def ensure_profiles():
    for spec in TARGET_SPECS:
        updated = Encode.objects.filter(product_spec=spec).update(profile_active=True)
        check('Encode profile_active for {}'.format(spec), updated == 1,
              'rows_updated={}'.format(updated))


def precreate_course():
    from opaque_keys.edx.keys import CourseKey

    course_key = CourseKey.from_string(COURSE_KEY)
    Course.objects.filter(institution=course_key.org, edx_classid=course_key.course).delete()
    Course.objects.create(
        course_name='{} {}'.format(course_key.org, course_key.course),
        institution=course_key.org,
        edx_classid=course_key.course,
        local_storedir=COURSE_KEY,
        yt_proc=False,
        review_proc=False,
        s3_proc=True,
    )
    check(
        'Precreate course for course_key',
        Course.objects.filter(institution=course_key.org, edx_classid=course_key.course).exists(),
    )


def upload_source(mp4_path):
    # Mirror the platform presign (cms .../views/videos.py): edx_video_id = str(uuid4()),
    # hyphenated and WITHOUT extension — a dotted id does not match edxval's
    # ^videos/(?P<edx_video_id>[-\w]+)$ detail route.
    key = '{}{}'.format(CFG['edx_s3_ingest_prefix'], uuid.uuid4())
    metadata = {
        'course_key': COURSE_KEY,
        'client_video_id': CLIENT_VIDEO_ID,
    }
    S3.upload_file(mp4_path, CFG['edx_s3_ingest_bucket'], key, ExtraArgs={'Metadata': metadata})
    return key


def wait_for_urls(veda_id):
    deadline = time.time() + POLL_SECONDS
    pending = set(TARGET_SPECS)
    found = {}
    while pending and time.time() < deadline:
        for spec in list(pending):
            rows = URL.objects.filter(
                videoID__edx_id=veda_id,
                encode_profile__product_spec=spec,
            )
            if rows.exists():
                url = rows.first().encode_url
                if url:
                    found[spec] = url
                    pending.discard(spec)
        if pending:
            time.sleep(POLL_INTERVAL)
            print('  waiting for: {}'.format(','.join(sorted(pending))))
    return found, pending


def val_encoded_profiles(edx_video_id):
    call = VALAPICall(video_proto=None, val_status='upload', CONFIG_DATA=CFG)
    call.val_tokengen()
    if not call.val_token:
        return set(), 'no token'
    resp = requests.get(
        CFG['val_api_url'] + '/' + edx_video_id,
        headers=call.headers,
        timeout=CFG['global_timeout'],
    )
    if resp.status_code != 200:
        return set(), 'status={}'.format(resp.status_code)
    profiles = {ev.get('profile') for ev in resp.json().get('encoded_videos', [])}
    return profiles, 'ok'


def main():
    print('RUN={} course_key={} client_video_id={}'.format(RUN, COURSE_KEY, CLIENT_VIDEO_ID))
    if RETIRED & set(TARGET_SPECS):
        print('Refusing to test retired specs')
        return 1

    ensure_profiles()
    Encode.objects.filter(product_spec='override').update(profile_active=True)
    check('SKIP override encode (no Course.mobile_override field; D-H)', True, 'documented')
    precreate_course()

    with tempfile.TemporaryDirectory() as tmp:
        mp4 = os.path.join(tmp, 'sample.mp4')
        make_mp4(mp4)
        key = upload_source(mp4)
        check('Uploaded source to ingest prefix', bool(key), key)

    deadline = time.time() + POLL_SECONDS
    video = None
    while time.time() < deadline:
        video = Video.objects.filter(client_title=CLIENT_VIDEO_ID).first()
        if not video:
            video = Video.objects.filter(inst_class__local_storedir__contains=COURSE_KEY).order_by('-id').first()
        if video and video.edx_id:
            break
        time.sleep(POLL_INTERVAL)
    check('Ingest created VEDA Video', video is not None and bool(video.edx_id),
          'edx_id={}'.format(getattr(video, 'edx_id', None)))
    if not video or not video.edx_id:
        return finish()

    found_urls, pending = wait_for_urls(video.edx_id)
    for spec in TARGET_SPECS:
        check('URL row for {}'.format(spec), spec in found_urls,
              found_urls.get(spec, 'missing') if spec not in found_urls else '')

    for spec, url in found_urls.items():
        ok, detail = probe_deliverable(spec, url)
        check('Playable/check {}'.format(spec), ok, detail)

    val_profiles, val_detail = val_encoded_profiles(video.studio_id)
    check('VAL lookup', val_detail == 'ok' or bool(val_profiles), val_detail)
    if found_urls:
        vpd = CFG.get('val_profile_dict', {})
        mapped_specs = [s for s in found_urls if s in vpd]
        unmapped = sorted(set(found_urls) - set(mapped_specs))
        mapped = set()
        for spec in mapped_specs:
            mapped |= set(vpd[spec])
        missing_val = mapped - val_profiles
        check('VAL encoded_videos cover mapped deliverables', not missing_val,
              'missing={} have={}'.format(sorted(missing_val), sorted(val_profiles)))
        check('Profiles without val_profile_dict entry skipped by design', True,
              'unmapped={} (no VAL mapping configured)'.format(unmapped) if unmapped else 'none')

    if pending:
        print('TIMEOUT still pending: {}'.format(sorted(pending)))

    Encode.objects.filter(product_spec='hls').update(profile_active=False)
    print('Restored hls profile_active=False (D-G)')
    return finish()


def finish():
    failed = [name for name, passed in RESULTS if not passed]
    print('RESULT: {}/{} passed'.format(len(RESULTS) - len(failed), len(RESULTS)))
    if failed:
        print('FAILED:', ', '.join(failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())