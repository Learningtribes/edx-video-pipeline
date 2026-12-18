"""
Shotgun producer-review gate (``VedaEncode.check_review_approved``).

The feature is retained but no measured tenant has ``review_proc`` enabled, so
``Shotgun`` is always stubbed. The contract that must survive the port is
fail-closed: anything short of an explicit approval keeps the video in review.
"""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from shotgun_api3 import ProtocolError

from control.veda_encode import VedaEncode
from VEDA_OS01.models import Course, Destination, Encode, Video

VEDA_ID = 'XXXXXXXX2016-V00TEST'


class ReviewGateTests(TestCase):

    def setUp(self):
        super().setUp()
        self.course = Course.objects.create(
            institution='XXX', edx_classid='XXXXX', review_proc=True, sg_projID=42,
        )
        Video.objects.create(inst_class=self.course, studio_id='12345', edx_id=VEDA_ID)
        self.encode = VedaEncode(course_object=self.course, veda_id=VEDA_ID)
        self.encode.sg_script_key = 'key'

        shotgun_patcher = patch('control.veda_encode.Shotgun')
        self.shotgun_cls = shotgun_patcher.start()
        self.addCleanup(shotgun_patcher.stop)
        self.sg = self.shotgun_cls.return_value

    def _tasks(self, status, entity_name='V00TEST'):
        self.sg.find.return_value = [{'entity': {'name': entity_name}, 'sg_status_list': status}]

    def test_no_script_key_means_gate_is_off(self):
        self.encode.sg_script_key = None
        self.assertTrue(self.encode.check_review_approved())
        self.shotgun_cls.assert_not_called()

    def test_missing_project_id_is_not_approved(self):
        # The column is non-nullable, so a None project can only come from a stand-in object.
        video = SimpleNamespace(inst_class=SimpleNamespace(sg_projID=None))
        with patch('control.veda_encode.Video.objects') as videos:
            videos.filter.return_value.latest.return_value = video
            self.assertFalse(self.encode.check_review_approved())
        self.shotgun_cls.assert_not_called()

    def test_protocol_error_on_connect_fails_closed(self):
        self.shotgun_cls.side_effect = ProtocolError('sg.example', 503, 'unavailable', {})
        self.assertFalse(self.encode.check_review_approved())

    def test_task_past_waiting_status_is_approved(self):
        self._tasks('fin')
        self.assertTrue(self.encode.check_review_approved())

    def test_task_still_waiting_is_not_approved(self):
        self._tasks('wtg')
        self.assertFalse(self.encode.check_review_approved())

    def test_no_matching_task_is_not_approved(self):
        self._tasks('fin', entity_name='SOMETHING_ELSE')
        self.assertFalse(self.encode.check_review_approved())

    def test_query_is_scoped_to_the_course_project(self):
        self._tasks('fin')
        self.encode.check_review_approved()
        filters = self.sg.find.call_args[0][1]
        self.assertIn(['project', 'is', {'type': 'Project', 'id': 42}], filters)

    def test_unapproved_video_gets_only_the_review_profile(self):
        self._tasks('wtg')
        Encode.objects.create(
            product_spec='review',
            encode_destination=Destination.objects.create(destination_name='d'),
            profile_active=True,
        )
        self.assertEqual(self.encode.determine_encodes(), {'review'})
