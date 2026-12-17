"""
Test upload processes
"""

import os
import sys
from django.test import TestCase

import boto3
from unittest.mock import PropertyMock, patch
from moto import mock_aws
from VEDA import utils

from control.veda_file_ingest import VideoProto
from control.veda_hotstore import Hotstore

sys.path.append(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)
)))


CONFIG_DATA = utils.get_config('test_config.yaml')


class TestHotstore(TestCase):

    def setUp(self):
        video_proto = VideoProto()
        video_proto.veda_id = 'XXXXXXXX2014-V00TEST'
        self.upload_filepath = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            'test_files',
            'OVTESTFILE_01.mp4'
        )

        with patch.object(Hotstore, '_READ_AUTH', PropertyMock(return_value=lambda: CONFIG_DATA)):
            self.hotstore = Hotstore(
                video_object=video_proto,
                upload_filepath=self.upload_filepath,
                video_proto=video_proto
            )

        # do s3 mocking
        mock = mock_aws()
        mock.start()
        conn = boto3.client('s3')
        conn.create_bucket(Bucket=CONFIG_DATA['veda_s3_hotstore_bucket'])
        self.addCleanup(mock.stop)

    def test_single_upload(self):
        """
        Verify S3 single part upload.
        """
        if self.hotstore.auth_dict is None:
            self.assertTrue(self.hotstore.upload() is False)
            return None

        self.hotstore.auth_dict['multi_upload_barrier'] = os.stat(self.upload_filepath).st_size + 1
        self.assertTrue(self.hotstore.upload())

    def test_multi_upload(self):
        """
        Verify S3 single multi-part upload.
        """
        if self.hotstore.auth_dict is None:
            self.assertTrue(self.hotstore.upload() is None)
            return None

        self.hotstore.auth_dict['multi_upload_barrier'] = 0
        self.assertTrue(self.hotstore.upload())

    def test_hotstore_key_uses_video_extension_not_path_dots(self):
        """Working paths without a dotted basename must not become bogus S3 keys."""
        self.hotstore.video_proto.file_extension = 'mp4'
        path_without_ext = os.path.join('/edx/var/veda/working', self.hotstore.video_proto.veda_id)
        self.hotstore.upload_filepath = path_without_ext
        self.assertEqual(self.hotstore._hotstore_key(), 'XXXXXXXX2014-V00TEST.mp4')
