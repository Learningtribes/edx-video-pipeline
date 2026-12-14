"""ffprobe must receive the media path as one argv element, never through a shell.

A file name that contains shell syntax is harmless as an argument and dangerous inside a
command string. The stand-in ffprobe records its argv so the test can see exactly what arrived.
"""
import os
import shutil
import stat
import tempfile
from unittest import TestCase
from unittest.mock import patch

from control.veda_file_ingest import VedaIngest
from control.veda_file_ingest import VideoProto as IngestVideoProto
from control.veda_utils import Metadata, VideoProto
from control.veda_video_validation import Validation

HOSTILE_NAMES = [
    "clip'; touch MARK; echo '.mp4",
    'clip$(touch MARK).mp4',
]


class FfprobeArgvTests(TestCase):

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.argv_file = os.path.join(self.tmp, 'argv.txt')
        script = os.path.join(self.tmp, 'ffprobe')
        with open(script, 'w') as handle:
            handle.write('#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n' % self.argv_file)
        os.chmod(script, os.stat(script).st_mode | stat.S_IEXEC)
        path_patcher = patch.dict(os.environ, {'PATH': self.tmp + os.pathsep + os.environ['PATH']})
        path_patcher.start()
        self.addCleanup(path_patcher.stop)
        self.workdir = os.path.join(self.tmp, 'work')
        os.mkdir(self.workdir)

    def _media(self, name):
        path = os.path.join(self.workdir, name)
        with open(path, 'wb') as handle:
            handle.write(b'not really a video')
        return path

    def _received_argv(self):
        with open(self.argv_file) as handle:
            return handle.read().splitlines()

    def _assert_no_side_effect(self):
        self.assertFalse(os.path.exists(os.path.join(self.workdir, 'MARK')))

    def test_validation_passes_a_hostile_name_as_one_argument(self):
        for name in HOSTILE_NAMES:
            with self.subTest(name=name):
                path = self._media(name)
                Validation(path, mezzanine=True).validate()
                self.assertEqual(self._received_argv(), [path])
                self._assert_no_side_effect()

    def test_ingest_probe_passes_a_hostile_name_as_one_argument(self):
        for name in HOSTILE_NAMES:
            with self.subTest(name=name):
                path = self._media(name)
                VedaIngest(course_object=None, video_proto=IngestVideoProto(), full_filename=path)._gather_metadata()
                self.assertEqual(self._received_argv(), [path])
                self._assert_no_side_effect()

    def test_metadata_probe_passes_a_hostile_name_as_one_argument(self):
        for name in HOSTILE_NAMES:
            with self.subTest(name=name):
                path = self._media(name)
                Metadata(video_proto=VideoProto(), full_filename=path)._METADATA()
                self.assertEqual(self._received_argv(), [path])
                self._assert_no_side_effect()
