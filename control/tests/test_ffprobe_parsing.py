"""
Parsing of real ``ffprobe`` output on the ingest and validation paths.

``ffprobe`` is replaced by a script that prints output captured from the pinned
ffmpeg 4.2.1-static binary. Other tests mock these paths away, so this is where
the bytes/str boundary of ``subprocess`` is actually crossed.
"""
import os
import shutil
import stat
import tempfile
import textwrap
from unittest import TestCase
from unittest.mock import patch

from control.veda_file_ingest import VedaIngest
from control.veda_file_ingest import VideoProto as IngestVideoProto
from control.veda_utils import Metadata, VideoProto
from control.veda_video_validation import Validation

# ffprobe 4.2.1-static on a 3 s, 640x360, 24 fps H.264 + AAC mp4
FFPROBE_OK = textwrap.dedent("""\
    Input #0, mov,mp4,m4a,3gp,3g2,mj2, from '/tmp/t.mp4':
      Metadata:
        major_brand     : isom
        minor_version   : 512
        compatible_brands: isomiso2avc1mp41
        encoder         : Lavf58.29.100
      Duration: 00:00:03.02, start: 0.000000, bitrate: 139 kb/s
        Stream #0:0(und): Video: h264 (High) (avc1 / 0x31637661), yuv420p, 640x360 [SAR 1:1 DAR 16:9], 55 kb/s, 24 fps, 24 tbr, 12288 tbn, 48 tbc (default)
        Metadata:
          handler_name    : VideoHandler
        Stream #0:1(und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, mono, fltp, 75 kb/s (default)
        Metadata:
          handler_name    : SoundHandler
    """)

FFPROBE_CORRUPT = "/tmp/t.mp4: Invalid data found when processing input\n"


class FfprobeParsingTests(TestCase):

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.media = os.path.join(self.tmp, 't.mp4')
        with open(self.media, 'wb') as handle:
            handle.write(b'not really a video')
        path_patcher = patch.dict(os.environ, {'PATH': self.tmp + os.pathsep + os.environ['PATH']})
        path_patcher.start()
        self.addCleanup(path_patcher.stop)

    def _fake_ffprobe(self, output):
        canned = os.path.join(self.tmp, 'ffprobe.out')
        with open(canned, 'w') as handle:
            handle.write(output)
        script = os.path.join(self.tmp, 'ffprobe')
        with open(script, 'w') as handle:
            handle.write('#!/bin/sh\ncat "%s"\n' % canned)
        os.chmod(script, os.stat(script).st_mode | stat.S_IEXEC)

    def test_validation_accepts_a_playable_mezzanine(self):
        self._fake_ffprobe(FFPROBE_OK)
        self.assertTrue(Validation(self.media, mezzanine=True).validate())

    def test_validation_rejects_corrupt_input(self):
        self._fake_ffprobe(FFPROBE_CORRUPT)
        self.assertFalse(Validation(self.media, mezzanine=True).validate())

    def test_metadata_probe_reads_duration_and_resolution(self):
        self._fake_ffprobe(FFPROBE_OK)
        proto = VideoProto()
        Metadata(video_proto=proto, full_filename=self.media)._METADATA()
        self.assertEqual(proto.duration, '00:00:03.02')
        self.assertEqual(proto.resolution, '640x360')
        self.assertEqual(proto.filesize, len(b'not really a video'))

    def test_ingest_probe_reads_duration_and_resolution(self):
        self._fake_ffprobe(FFPROBE_OK)
        proto = IngestVideoProto()
        VedaIngest(course_object=None, video_proto=proto, full_filename=self.media)._gather_metadata()
        self.assertEqual(proto.duration, '00:00:03.02')
        self.assertEqual(proto.resolution, '640x360')
        self.assertEqual(proto.filesize, len(b'not really a video'))
