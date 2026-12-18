"""S3 contract (plan section 7.3, step 8a), run inside the veda-web container:

    docker exec -i veda-py313-veda-web-1 python - < docker/py313/contract/s3_contract.py

Real LocalStack S3, real MySQL, real ffprobe, real discovery/ingest/hotstore code. Only the
VAL HTTP client is replaced, because 8a must not need a platform.

veda-ingest must be stopped first (run_8a.sh does it); otherwise the daemon races the test for
the objects it uploads.
"""
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

sys.path.insert(0, '/edx/app/veda-pipeline')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'VEDA.settings.docker')

import django  # noqa: E402

django.setup()

from control.s3_utils import list_keys, s3_client  # noqa: E402
from control.veda_file_discovery import FileDiscovery  # noqa: E402
from VEDA.utils import get_config  # noqa: E402
from VEDA_OS01.models import Course, Video  # noqa: E402

CFG = get_config()
RUN = uuid.uuid4().hex[:8]
COURSE_KEY = 'course-v1:C8A{}+S3+2026'.format(RUN[:4].upper())
S3 = s3_client()


def make_mp4(path):
    subprocess.run(
        ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=25',
         '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '3', '-pix_fmt', 'yuv420p', path],
        check=True,
    )


def put_source(path, metadata):
    key = '{}{}'.format(CFG['edx_s3_ingest_prefix'], uuid.uuid4())
    S3.upload_file(path, CFG['edx_s3_ingest_bucket'], key, ExtraArgs={'Metadata': metadata})
    return key


def keys_in(bucket, prefix):
    return set(list_keys(S3, bucket, prefix, '/'))


class S3Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.mp4 = os.path.join(cls.tmp.name, 'sample.mp4')
        make_mp4(cls.mp4)
        cls.bucket = CFG['edx_s3_ingest_bucket']
        cls.created_keys = []

    @classmethod
    def tearDownClass(cls):
        for bucket, key in cls.created_keys:
            S3.delete_object(Bucket=bucket, Key=key)
        Video.objects.filter(inst_class__institution__startswith='C8A').delete()
        Course.objects.filter(institution__startswith='C8A').delete()
        cls.tmp.cleanup()

    def ingest(self, metadata):
        """Upload one object and run the real discovery pass; returns (key, VAL statuses)."""
        key = put_source(self.mp4, metadata)
        self.created_keys.append((self.bucket, key))
        hotstore_before = keys_in(CFG['veda_s3_hotstore_bucket'], '')
        val = mock.Mock()
        with mock.patch('control.veda_file_ingest.VALAPICall', val), \
                mock.patch('control.veda_file_discovery.VALAPICall', val), \
                mock.patch('control.veda_heal.VALAPICall', val):
            FileDiscovery().discover_studio_ingested_videos()
        statuses = [c.kwargs.get('val_status') for c in val.call_args_list]
        new_hotstore = keys_in(CFG['veda_s3_hotstore_bucket'], '') - hotstore_before
        for k in new_hotstore:
            self.created_keys.append((CFG['veda_s3_hotstore_bucket'], k))
        return key, statuses, new_hotstore

    def assert_moved(self, key, prefix):
        name = os.path.basename(key)
        self.assertNotIn(key, keys_in(self.bucket, CFG['edx_s3_ingest_prefix']))
        moved = '{}{}'.format(prefix, name)
        self.assertIn(moved, keys_in(self.bucket, prefix))
        self.created_keys.append((self.bucket, moved))

    def assert_ingested(self, course_id, key, statuses, new_hotstore):
        self.assert_moved(key, CFG['edx_s3_processed_prefix'])
        video = Video.objects.get(studio_id=os.path.basename(key))
        self.assertEqual(video.client_title, 'sample.mp4')
        self.assertIn(course_id, video.inst_class.local_storedir.split(','))
        self.assertEqual(video.video_orig_extension, 'mp4')
        self.assertTrue(video.video_orig_duration.startswith('00:00:03'), video.video_orig_duration)
        self.assertEqual(
            [k for k in new_hotstore if k.startswith(video.edx_id + '.')],
            ['{}.mp4'.format(video.edx_id)],
        )
        self.assertIn('ingest', statuses)
        self.assertEqual(Video.objects.get(pk=video.pk).video_trans_status, 'Queue')

    def test_lowercase_metadata_keys_are_read_and_source_moves_to_processed(self):
        self.assert_ingested(COURSE_KEY, *self.ingest({'client_video_id': 'sample.mp4', 'course_key': COURSE_KEY}))

    def test_mixed_case_metadata_keys_are_read_through_lowercase_lookup(self):
        course_id = COURSE_KEY + 'M'
        self.assert_ingested(course_id, *self.ingest({'Client_Video_ID': 'sample.mp4', 'COURSE_KEY': course_id}))

    def test_unknown_course_is_rejected_and_val_is_told(self):
        key, statuses, new_hotstore = self.ingest({'client_video_id': 'sample.mp4', 'course_key': 'not-a-course-key'})
        self.assert_moved(key, CFG['edx_s3_rejected_prefix'])
        self.assertEqual(new_hotstore, set())
        self.assertIn('invalid_token', statuses)
        self.assertFalse(Video.objects.filter(studio_id=os.path.basename(key)).exists())

    def test_requests_are_sigv4_on_the_configured_region(self):
        self.assertEqual(S3._request_signer._signature_version, 's3v4')
        self.assertEqual(S3.meta.region_name, os.environ['AWS_DEFAULT_REGION'])


if __name__ == '__main__':
    unittest.main(argv=['s3_contract'], verbosity=2)
