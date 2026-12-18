
import os
import sys
from django.test import TestCase
from ddt import data, ddt, unpack

from unittest.mock import PropertyMock, patch

import requests
import responses

from control.veda_val import VALAPICall
from VEDA import utils
from control.veda_file_ingest import VideoProto
from VEDA_OS01.models import Course, Destination, Encode, URL, Video
from VEDA_OS01.utils import ValTranscriptStatus


requests.packages.urllib3.disable_warnings()
"""
This is an API connection test
set to pass if instance_config.yaml is missing
"""

sys.path.append(os.path.dirname(os.path.dirname(__file__)))

CONFIG_DATA = utils.get_config('test_config.yaml')


@ddt
class TestVALAPI(TestCase):

    def setUp(self):
        self.VP = VideoProto(
            client_title='Test Title',
            veda_id='TESTID'
        )

        with patch.object(VALAPICall, '_AUTH', PropertyMock(return_value=lambda: CONFIG_DATA)):
            self.VAC = VALAPICall(
                video_proto=self.VP,
                val_status='complete'
            )

        self.auth_yaml = CONFIG_DATA

    def test_val_setup(self):
        # register val url to send api response
        responses.add(responses.POST, CONFIG_DATA['val_token_url'], '{"access_token": "1234567890"}', status=200)

        salient_variables = [
            'val_api_url',
            'val_client_id',
            'val_password',
            'val_secret_key',
            'val_username',
            'val_token_url',
        ]
        for salient_variable in salient_variables:
            self.assertTrue(len(self.VAC.auth_dict[salient_variable]) > 0)

    @responses.activate
    def test_val_connection(self):
        # register val url to send api response
        responses.add(responses.POST, CONFIG_DATA['val_token_url'], '{"access_token": "1234567890"}', status=200)
        responses.add(responses.GET, CONFIG_DATA['val_api_url'], status=200)

        self.VAC.val_tokengen()
        self.assertFalse(self.VAC.val_token is None)
        # edxval authenticates with JwtAuthentication, which only reads the `JWT` prefix
        self.assertEqual(self.VAC.headers['Authorization'], 'JWT 1234567890')

        response = requests.get(
            self.VAC.auth_dict['val_api_url'],
            headers=self.VAC.headers,
            timeout=20
        )

        self.assertFalse(response.status_code == 404)
        self.assertFalse(response.status_code > 299)

    def test_unique_course_entries_sends_each_course_once(self):
        """
        VAL rejects duplicate course rows with HTTP 500, so each course id is sent once,
        in first-seen order, and blank ids are dropped.
        """
        entries = VALAPICall._unique_course_entries(
            ['course-v1:EDX+A+1', 'course-v1:EDX+A+1 ', '', 'course-v1:EDX+B+2']
        )
        self.assertEqual(entries, [{'course-v1:EDX+A+1': None}, {'course-v1:EDX+B+2': None}])

    @data(
        {
            'encode_list': [],
            'val_status': 'file_complete',
            'expected_response': False
        },
        {
            'encode_list': [],
            'val_status': ValTranscriptStatus.TRANSCRIPT_READY,
            'expected_response': False
        },
        {
            'encode_list': [],
            'val_status': ValTranscriptStatus.TRANSCRIPTION_IN_PROGRESS,
            'expected_response': False
        },
        {
            'encode_list': ['abc.mp4'],
            'val_status': 'file_complete',
            'expected_response': True
        },
        {
            'encode_list': ['abc.mp4'],
            'val_status': ValTranscriptStatus.TRANSCRIPT_READY,
            'expected_response': True
        },
        {
            'encode_list': ['abc.mp4'],
            'val_status': ValTranscriptStatus.TRANSCRIPTION_IN_PROGRESS,
            'expected_response': True
        },
    )
    @unpack
    def test_val_should_update_status(self, encode_list, val_status, expected_response):
        """
        Verify that `should_update_status` works as expected.
        """
        response = self.VAC.should_update_status(encode_list, val_status)
        self.assertEqual(response, expected_response)

    def test_profile_determiner_warns_on_unmapped_deliver_profile(self):
        """
        A delivered profile without a val_profile_dict entry is skipped silently
        today; it must at least log a warning so the gap is observable.
        """
        self.VAC.encode_profile = 'desktop_webm'
        self.assertNotIn('desktop_webm', self.auth_yaml['val_profile_dict'])
        with self.assertLogs('control.veda_val', level='WARNING') as captured:
            self.VAC.profile_determiner(val_api_return=[])
        self.assertIn('desktop_webm', captured.output[0])
        self.assertEqual(self.VAC.encode_data, [])

    def test_profile_determiner_warns_on_unmapped_url_row(self):
        """
        Existing URL rows whose product_spec has no val_profile_dict entry are
        excluded from the VAL payload; that exclusion must be logged.
        """
        course = Course.objects.create(institution='TEST', edx_classid='VALTEST')
        video = Video.objects.create(inst_class=course, studio_id='test.mp4', edx_id='TESTID')
        encode = Encode.objects.create(
            product_spec='desktop_webm',
            encode_destination=Destination.objects.create(destination_name='test'),
        )
        URL.objects.create(
            videoID=video,
            encode_profile=encode,
            encode_url='http://example.com/test_MB1.mp4',
        )

        # veda_file_ingest.VideoProto hardcodes veda_id=None; the ingest flow
        # assigns it after cataloguing, so emulate that here.
        self.VAC.video_proto.veda_id = 'TESTID'
        self.VAC.encode_profile = None
        with self.assertLogs('control.veda_val', level='WARNING') as captured:
            self.VAC.profile_determiner(val_api_return=[])
        self.assertTrue(any('desktop_webm' in line for line in captured.output))
        self.assertEqual(self.VAC.encode_data, [])
