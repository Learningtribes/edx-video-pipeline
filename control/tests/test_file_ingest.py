import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from django.test import TestCase
import requests

from control.veda_file_ingest import VedaIngest, VideoProto
from VEDA_OS01.models import Course, Video

"""
This is an API connection test
set to pass if instance_config.yaml is missing

"""
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

requests.packages.urllib3.disable_warnings()


class TestIngest(TestCase):

    def setUp(self):
        self.VP = VideoProto(
            s3_filename=None,
            client_title='OVTESTFILE_01',
            file_extension='mp4'
        )
        self.VI = VedaIngest(
            course_object=None,
            video_proto=self.VP
        )

    def test_file_ingest(self):
        pass


class TestCorruptIngestRecord(TestCase):
    """A file that fails validation must be cataloged without crashing."""

    def setUp(self):
        self.workdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.workdir, ignore_errors=True)
        self.course = Course.objects.create(
            institution='TESTORG',
            edx_classid='TEST101',
            semesterid='2026',
        )
        self.VP = VideoProto(
            s3_filename='corrupt-studio-id',
            client_title='corrupt.mp4',
            file_extension='mp4',
        )
        self.VI = VedaIngest(
            course_object=self.course,
            video_proto=self.VP,
            node_work_directory=self.workdir,
        )

    def test_corrupt_file_cataloged_without_crash(self):
        # database_record() derives full_filename from the work directory
        # and the studio upload id, and requires the file to exist locally.
        with open(os.path.join(self.workdir, 'corrupt-studio-id'), 'wb') as f:
            f.write(b'not a video')

        with mock.patch('control.veda_file_ingest.Validation') as validation_cls:
            validation_cls.return_value.validate.return_value = False
            self.VI.database_record()

        video = Video.objects.get(studio_id='corrupt-studio-id')
        self.assertEqual(video.video_trans_status, 'Corrupt File')
        self.assertFalse(video.video_active)
        self.assertTrue(self.VI.complete)
        self.assertEqual(self.VI.video_proto.veda_id, video.edx_id)


def main():
    unittest.main()

if __name__ == '__main__':
    sys.exit(main())
