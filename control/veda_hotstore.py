
import logging
import os
import shutil
import sys
from os.path import expanduser

from control.s3_utils import S3Error, s3_client, upload_file
from VEDA.utils import get_config

homedir = expanduser("~")

LOGGER = logging.getLogger(__name__)
# TODO: Remove this temporary logging to stdout
logging.basicConfig(stream=sys.stdout, level=logging.INFO)


class Hotstore(object):
    """
    Upload file to hotstore (short term storage, s3 objects)
    """

    def __init__(self, video_proto, upload_filepath, **kwargs):
        self.video_proto = video_proto
        self.upload_filepath = upload_filepath
        # is this a final/encode file?
        self.endpoint = kwargs.get('endpoint', False)

        self.auth_dict = self._READ_AUTH()
        self.endpoint_url = None

    def _READ_AUTH(self):
        return get_config()

    def upload(self):
        if self.auth_dict is None:
            return False

        if not os.path.exists(self.upload_filepath):
            LOGGER.error('[HOTSTORE] Local file not found')
            return False

        if 'LOCAL_STORAGE' in self.auth_dict.keys():
            if self.auth_dict['LOCAL_STORAGE']:
                source_video_file = self.upload_filepath
                source_metadata_file = self.upload_filepath + '.txt'
                destination_video_file = self.auth_dict['LOCAL_WORK_DIR'] + '/veda/' + os.path.basename(source_video_file)
                destination_metadata_file = self.auth_dict['LOCAL_WORK_DIR'] + '/veda/' + os.path.basename(source_metadata_file)
                shutil.copy(source_video_file, destination_video_file)
                shutil.move(source_metadata_file, destination_metadata_file)
                return True
            else:
                LOGGER.error('[DISCOVERY] check LOCAL_STORAGE value')
                return False

        return self._upload_to_s3()

    def _target_bucket(self):
        if self.endpoint is False:
            return self.auth_dict['veda_s3_hotstore_bucket']
        return self.auth_dict['edx_s3_endpoint_bucket']

    def _hotstore_key(self):
        extension = getattr(self.video_proto, 'file_extension', None) or ''
        if not extension:
            _, extension = os.path.splitext(self.upload_filepath)
            extension = extension.lstrip('.')
        if extension:
            return '{}.{}'.format(self.video_proto.veda_id, extension)
        return self.video_proto.veda_id

    def _upload_to_s3(self):
        """
        Upload with boto3 TransferManager (auto single-/multipart).
        """
        bucket = self._target_bucket()
        key = self._hotstore_key()
        try:
            client = s3_client()
            upload_file(
                client,
                self.upload_filepath,
                bucket,
                key,
                multipart_threshold=self.auth_dict['multi_upload_barrier'],
                multipart_chunksize=10 * 1024 * 1024,
            )
            return True
        except S3Error:
            LOGGER.error('[HOTSTORE] No bucket connection / upload failure')
            return False
