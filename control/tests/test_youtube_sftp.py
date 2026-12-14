"""
YouTube SFTP paths, ported from ``pysftp`` to ``paramiko``.

``yt_proc`` is off on every measured tenant, so the real server is never reached;
``paramiko`` is stubbed and the call sequence is what is asserted.
"""
import datetime
import os
import shutil
import tempfile
from unittest.mock import MagicMock, call, patch

import paramiko
from django.test import TestCase

from control import veda_deliver_youtube
from control.veda_deliver_youtube import DeliverYoutube
from VEDA_OS01.models import Course, Video
from youtube_callback import sftp_id_retrieve

VEDA_ID = 'XXXXXXXX2016-V00TEST'


class DeliverYoutubeTests(TestCase):

    def setUp(self):
        super().setUp()
        self.work_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work_dir, True)
        work_patcher = patch.object(veda_deliver_youtube, 'WORK_DIRECTORY', self.work_dir)
        work_patcher.start()
        self.addCleanup(work_patcher.stop)

        # batch_uploader creates this marker next to the code when it is missing.
        marker = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'youtube_callback', 'static_files', 'delivery.complete',
        )
        if not os.path.exists(marker):
            self.addCleanup(lambda: os.path.exists(marker) and os.remove(marker))

        course = Course.objects.create(institution='XXX', edx_classid='XXXXX', yt_logon='yt-user')
        video = Video.objects.create(inst_class=course, studio_id='12345', edx_id=VEDA_ID)
        self.csv_path = os.path.join(self.work_dir, VEDA_ID + '_100.csv')
        with open(self.csv_path, 'w') as handle:
            handle.write('metadata')

        self.deliver = DeliverYoutube(VEDA_ID, 'yt')
        self.deliver.video = video
        self.deliver.course = course
        self.deliver.file = VEDA_ID + '_100.mp4'

        client_patcher = patch('control.veda_deliver_youtube.paramiko.SSHClient')
        self.client = client_patcher.start().return_value
        self.addCleanup(client_patcher.stop)
        key_patcher = patch('control.veda_deliver_youtube.paramiko.RSAKey.from_private_key_file')
        self.load_key = key_patcher.start()
        self.addCleanup(key_patcher.stop)
        self.sftp = self.client.open_sftp.return_value

    def test_connects_with_course_login_key_and_google_port(self):
        self.deliver.batch_uploader()
        self.client.connect.assert_called_once_with(
            hostname='partnerupload.google.com',
            username='yt-user',
            pkey=self.load_key.return_value,
            port=19321,
        )

    def test_uploads_video_sidecar_then_delivery_complete_in_order(self):
        self.deliver.batch_uploader()
        names = [c[0][1] for c in self.sftp.put.call_args_list]
        self.assertEqual(names, [VEDA_ID + '_100.mp4', VEDA_ID + '_100.csv', 'delivery.complete'])
        # A timestamp directory is created and entered before anything is uploaded.
        method_names = [c[0] for c in self.sftp.method_calls]
        self.assertEqual(method_names[:2], ['mkdir', 'chdir'])
        self.assertEqual(self.sftp.mkdir.call_args[1], {'mode': 0o660})

    def test_closes_connection_and_removes_local_csv(self):
        self.deliver.batch_uploader()
        self.sftp.close.assert_called_once_with()
        self.client.close.assert_called_once_with()
        self.assertFalse(os.path.exists(self.csv_path))

    def test_authentication_failure_is_logged_not_raised(self):
        self.client.connect.side_effect = paramiko.ssh_exception.AuthenticationException('denied')
        self.deliver.batch_uploader()
        self.client.open_sftp.assert_not_called()
        self.client.close.assert_called_once_with()
        self.assertFalse(os.path.exists(self.csv_path))


class SftpDownloadTests(TestCase):

    def setUp(self):
        super().setUp()
        self.work_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.work_dir, True)
        work_patcher = patch.object(sftp_id_retrieve, 'workdir', self.work_dir)
        work_patcher.start()
        self.addCleanup(work_patcher.stop)

        self.course = Course.objects.create(institution='XXX', edx_classid='XXXXX', yt_logon='yt-user')
        client_patcher = patch('youtube_callback.sftp_id_retrieve.paramiko.SSHClient')
        self.client = client_patcher.start().return_value
        self.addCleanup(client_patcher.stop)
        key_patcher = patch('youtube_callback.sftp_id_retrieve.paramiko.RSAKey.from_private_key_file')
        key_patcher.start()
        self.addCleanup(key_patcher.stop)
        self.sftp = self.client.open_sftp.return_value

    @staticmethod
    def _entry(name, age_days=0):
        entry = MagicMock()
        entry.filename = name
        entry.st_mtime = (datetime.datetime.now() - datetime.timedelta(days=age_days)).timestamp()
        return entry

    def test_every_remote_directory_is_crawled_and_the_connection_closed(self):
        self.sftp.listdir_attr.return_value = [self._entry('1700000000'), self._entry('1700000001')]
        with patch.object(sftp_id_retrieve, 'crawl_sftp') as crawl:
            sftp_id_retrieve.xml_csv_downloader(self.course)
        self.assertEqual([c[1]['d'].filename for c in crawl.call_args_list], ['1700000000', '1700000001'])
        self.sftp.close.assert_called_once_with()
        self.client.close.assert_called_once_with()

    def test_authentication_failure_is_logged_and_connection_closed(self):
        self.client.connect.side_effect = paramiko.ssh_exception.AuthenticationException('denied')
        sftp_id_retrieve.xml_csv_downloader(self.course)
        self.client.open_sftp.assert_not_called()
        self.client.close.assert_called_once_with()

    def test_ssh_error_while_connecting_is_logged_not_raised(self):
        self.client.connect.side_effect = paramiko.ssh_exception.SSHException('boom')
        sftp_id_retrieve.xml_csv_downloader(self.course)
        self.client.close.assert_called_once_with()

    def test_listing_failure_is_logged_and_connection_closed(self):
        self.sftp.listdir_attr.side_effect = IOError('listing failed')
        sftp_id_retrieve.xml_csv_downloader(self.course)
        self.sftp.close.assert_called_once_with()
        self.client.close.assert_called_once_with()

    def test_crawl_downloads_recent_xml_and_csv_only(self):
        self.sftp.listdir_attr.return_value = [
            self._entry('report-1.xml'), self._entry('report-2.csv'), self._entry('notes.txt'),
        ]
        sftp_id_retrieve.crawl_sftp(self._entry('1700000000'), self.sftp)
        self.assertEqual(self.sftp.get.call_args_list, [
            call('report-1.xml', os.path.join(self.work_dir, 'report-10.xml')),
            call('report-2.csv', os.path.join(self.work_dir, 'report-20.csv')),
        ])
        self.assertEqual(self.sftp.chdir.call_args_list, [call('1700000000'), call('..')])

    def test_crawl_skips_old_directories_and_marker_files(self):
        for entry in (self._entry('1700000000', age_days=30),
                      self._entry('files_to_be_removed.txt'),
                      self._entry('FAILED')):
            sftp_id_retrieve.crawl_sftp(entry, self.sftp)
        self.sftp.chdir.assert_not_called()
        self.sftp.get.assert_not_called()

    def test_crawl_does_not_overwrite_an_existing_download(self):
        open(os.path.join(self.work_dir, 'report-10.xml'), 'w').close()
        self.sftp.listdir_attr.return_value = [self._entry('report-1.xml')]
        sftp_id_retrieve.crawl_sftp(self._entry('1700000000'), self.sftp)
        self.sftp.get.assert_called_once_with('report-1.xml', os.path.join(self.work_dir, 'report-11.xml'))
