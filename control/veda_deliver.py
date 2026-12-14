"""
VEDA Delivery:
Determine the destination and upload to the appropriate
endpoint via the custom methods

"""
import datetime
import logging
import shutil
from os.path import expanduser

import os
import sys

import requests
from django.urls import reverse

from control.control_env import *  # noqa: F401,F403
from control.s3_utils import S3Error, delete_key, download_file, s3_client, upload_file
from control.veda_deliver_cielo import Cielo24Transcript
from control.veda_deliver_youtube import DeliverYoutube
from control.veda_utils import Metadata, Output, VideoProto
from control.veda_val import VALAPICall
from control.veda_video_validation import Validation
from VEDA.utils import build_url, delete_directory_contents, extract_course_org, get_config
from VEDA_OS01 import utils
from VEDA_OS01.models import (TranscriptCredentials, TranscriptProvider,
                              TranscriptStatus)

try:
    from control.veda_deliver_3play import ThreePlayMediaClient
except ImportError:
    from veda_deliver_3play import ThreePlayMediaClient

LOGGER = logging.getLogger(__name__)
# TODO: Remove this temporary logging to stdout
logging.basicConfig(stream=sys.stdout, level=logging.INFO)

homedir = expanduser("~")


class VedaDelivery(object):

    def __init__(self, veda_id, encode_profile, **kwargs):
        self.veda_id = veda_id
        self.encode_profile = encode_profile
        self.auth_dict = kwargs.get('CONFIG_DATA', get_config())
        # Internal Methods
        self.video_query = None
        self.encode_query = None
        self.encoded_file = None
        self.node_work_directory = kwargs.get('node_work_directory', WORK_DIRECTORY)
        self.hotstore_url = None
        self.status = None
        self.endpoint_url = None
        self.video_proto = None
        self.val_status = None

    def run(self):
        """
        Check the destination, route via available methods,
        throw error if method is not extant
        """
        LOGGER.info('[DELIVERY] {video_id} : {encode}'.format(video_id=self.veda_id, encode=self.encode_profile))
        if self.encode_profile == 'hls':
            # HLS encodes are a pass through
            self.hls_run()

        else:
            if os.path.exists(WORK_DIRECTORY):
                delete_directory_contents(WORK_DIRECTORY)

            self._INFORM_INTAKE()

            if self._VALIDATE() is False and \
                    self.encode_profile != 'youtube' and self.encode_profile != 'review':
                self._CLEANUP()
                return None

            self._DETERMINE_ROUTE()

        if self._VALIDATE_URL() is False and self.encode_profile != 'hls':
            # For youtube URLs (not able to validate right away)
            return

        """
        if present, set cloudfront distribution
        example endpoint:
            https://d2f1egay8yehza.cloudfront.net/V004300_MB1.mp4

        """
        if self.encode_profile == 'youtube':
            self._CLEANUP()
            # We only want to generate transcripts when all the encodings(except for YT and Review) are done.
            if utils.is_video_ready(self.video_query.edx_id, ignore_encodes=['review', 'youtube']):
                self.start_transcription()
            return None

        if self.encode_profile == 'review':
            # No need to start transcription here separately as the `self.encode_profile == 'youtube'`
            # will take care for this encode profile as well.
            return None

        if not 'LOCAL_STORAGE' in self.auth_dict.keys():
            if self.auth_dict['edx_cloudfront_prefix'] is not None:

                self.endpoint_url = '/'.join((
                    self.auth_dict['edx_cloudfront_prefix'],
                    self.encoded_file
                ))

        if 'USE_CDN' in self.auth_dict.keys():
            self.endpoint_url = '/'.join((self.auth_dict['CDN_URL'],self.encoded_file))

        # HLS is uploaded by the encode worker; deliver only records the URL. Fill
        # filesize from the master playlist when the product bytes are not local.
        # Prefer edx_s3_endpoint_url for the HEAD: edx_cloudfront_prefix is often a
        # host-only URL (127.0.0.1) that containers cannot reach.
        if self.encode_profile == 'hls' and self.encoded_file and not getattr(self.video_proto, 'filesize', None):
            head_base = self.auth_dict.get('edx_s3_endpoint_url') or self.endpoint_url
            if head_base:
                try:
                    head_url = self.endpoint_url if head_base == self.endpoint_url else '/'.join(
                        (head_base.rstrip('/'), self.encoded_file)
                    )
                    head = requests.head(head_url, timeout=10)
                    self.video_proto.filesize = int(head.headers.get('Content-Length') or 0)
                except Exception:  # pylint: disable=broad-except
                    self.video_proto.filesize = 0

        u1 = URL(
            videoID=self.video_query,
            encode_profile=self.encode_query,
            encode_url=self.endpoint_url,
            url_date=datetime.datetime.utcnow().replace(tzinfo=utc),
        )
        u1.encode_duration = self.video_proto.duration
        u1.encode_bitdepth = self.video_proto.bitrate
        u1.encode_size = self.video_proto.filesize
        u1.save()

        self.status = self._DETERMINE_STATUS()
        self._UPDATE_DATA()
        self._CLEANUP()
        LOGGER.info('[DELIVERY] {video_id} : complete'.format(video_id=self.veda_id))
        # We only want to generate transcripts when all the encodings(except for YT and Review) are done.
        if utils.is_video_ready(self.video_query.edx_id, ignore_encodes=['review', 'youtube']):
            self.start_transcription()

    def start_transcription(self):
        """
        Kick off the transcription process.

        NOTE: Transcription should be started without waiting for YT/Review encodings.
        """
        if self.video_query.process_transcription:
            encode_query = Encode.objects.get(
                product_spec='desktop_mp4'
            )

            encoded_file = u'{video_id}_{suffix}.{ext}'.format(
                video_id=self.veda_id,
                suffix=encode_query.encode_suffix,
                ext=encode_query.encode_filetype
            )

            # 3PlayMedia
            if self.video_query.provider == TranscriptProvider.THREE_PLAY:
                self.start_3play_transcription_process(encoded_file)

            # Cielo24
            if self.video_query.provider == TranscriptProvider.CIELO24:
                self.cielo24_transcription_flow(encoded_file)

    def hls_run(self):
        """
        Get information about encode for URL validation/record

        """
        self.video_query = Video.objects.filter(edx_id=self.veda_id).latest()
        self.video_proto = VideoProto(
            veda_id=self.video_query.edx_id,
            val_id=self.video_query.studio_id,
            client_title=self.video_query.client_title,
            duration=self.video_query.video_orig_duration,
            bitrate='0',
            s3_filename=self.video_query.studio_id,
            platform_course_url=self.video_query.inst_class.course_runs
        )
        self.encode_query = Encode.objects.get(
            product_spec=self.encode_profile
        )

        self.encoded_file = '/'.join((
            self.video_query.edx_id,
            '{file_name}.{ext}'.format(file_name=self.video_query.edx_id, ext='m3u8')
        ))

    def _INFORM_INTAKE(self):
        """
        Collect all salient metadata and
        intake the file into the purvey of the methods
        """
        self.video_proto = VideoProto()
        self.video_query = Video.objects.filter(edx_id=self.veda_id).latest()
        self.encode_query = Encode.objects.get(
            product_spec=self.encode_profile
        )
        self.encoded_file = '%s_%s.%s' % (
            self.veda_id,
            self.encode_query.encode_suffix,
            self.encode_query.encode_filetype
        )

        if 'LOCAL_STORAGE' in self.auth_dict.keys():
            if self.auth_dict['LOCAL_STORAGE']:
                source_video_file = self.auth_dict['LOCAL_WORK_DIR'] + '/veda/' + self.encoded_file
                shutil.copy(source_video_file, os.path.join(self.node_work_directory, self.encoded_file))
        else:
            self.hotstore_url = '/'.join((
                'https:/',
                's3.amazonaws.com',
                self.auth_dict['veda_deliverable_bucket'],
                self.encoded_file
            ))

            try:
                client = s3_client()
                download_file(
                    client,
                    self.auth_dict['veda_deliverable_bucket'],
                    self.encoded_file,
                    os.path.join(self.node_work_directory, self.encoded_file),
                )
            except S3Error:
                LOGGER.error('[DELIVERY] {url} : BOTO/S3 Communication or object error'.format(url=self.hotstore_url))
                return

        """
        Utilize Metadata method in veda_utils -- can later
        move this out into it's own utility method
        """
        VM = Metadata(
            video_proto=self.video_proto,
            full_filename=os.path.join(
                self.node_work_directory,
                self.encoded_file
            )
        )
        VM._METADATA()

        if not isinstance(self.video_proto.duration, int) and ':' not in self.video_proto.duration:
            LOGGER.error('[DELIVERY] {id} : Duration Failure'.format(id=self.video_proto.veda_id))
            return

        self.video_proto.duration = Output._seconds_from_string(
            duration=self.video_proto.duration
        )
        self.video_proto.s3_filename = self.video_query.studio_id
        """
        Further information for VAL
        """
        self.video_proto.veda_id = self.video_query.edx_id
        self.video_proto.platform_course_url = self.video_query.inst_class.course_runs
        self.video_proto.client_title = self.video_query.client_title

    def _VALIDATE(self):
        V = Validation(
            videofile=os.path.join(
                self.node_work_directory,
                self.encoded_file
            ),
            mezzanine=False,
            veda_id=self.veda_id
        )
        return V.validate()

    def _CLEANUP(self):
        """
        check for workflow simplification
        """
        if self.auth_dict['veda_deliverable_bucket'] == \
                self.auth_dict['edx_s3_endpoint_bucket']:
            return
        try:
            delete_key(s3_client(), self.auth_dict['veda_deliverable_bucket'], self.encoded_file)
        except S3Error:
            return

    def _DETERMINE_STATUS(self):
        """
        Get status from heal method
        """
        VF = Metadata(
            video_object=self.video_query
        )
        encode_list = VF._FAULT(
            video_object=self.video_query
        )
        if len(encode_list) == 0:
            return 'Complete'
        else:
            return 'Progress'

    def _UPDATE_DATA(self):
        if self.status is None:
            return None

        Video.objects.filter(
            pk=self.video_query.pk
        ).update(
            video_trans_status=self.status
        )

        if self.encode_profile == 'review':
            return None

        if self.status == 'Complete':
            self.val_status = 'file_complete'
        else:
            self.val_status = 'transcode_active'

        VAC = VALAPICall(
            video_proto=self.video_proto,
            val_status=self.val_status,
            endpoint_url=self.endpoint_url,
            encode_profile=self.encode_profile,
            CONFIG_DATA=self.auth_dict
        )
        VAC.call()

    def _VALIDATE_URL(self):
        """
        Protect against youtube, which does not supply
        a valid endpoint URl right away, and is covered in
        another method...we'll return 'None' for that
        """
        if self.endpoint_url is None:
            return False

        u = requests.head(self.endpoint_url)
        if u.status_code > 399:
            return False

        return True

    def _DETERMINE_ROUTE(self):
        """
        cascade to methods, check for eligibility
        within methods (eg, 3play, etc)

        """
        if not os.path.exists(
            os.path.join(
                self.node_work_directory,
                self.encoded_file
            )
        ):
            LOGGER.error('[DELIVERY] {file} : No file for routing'.format(file=self.encoded_file))
            return
        '''
        Destination Nicks:
            S31
            YT1
            YTR
            LBO
            HLS
        '''
        if self.encode_query.encode_destination.destination_nick == 'S31' or self.encode_profile == 'override':
            if 'LOCAL_STORAGE' in self.auth_dict.keys():
                if self.auth_dict['LOCAL_STORAGE']:
                    source_video_file = os.path.join(self.node_work_directory, self.encoded_file)
                    destination_video_file = self.auth_dict['LOCAL_WORK_DIR'] + '/online/' + self.encoded_file
                    try:
                        shutil.copy(source_video_file, destination_video_file)
                    except:
                        LOGGER.error('[DELIVERY] move file Error')
                        delivered = False
                    self.endpoint_url = self.auth_dict['LOCAL_VIDEO_URL'] + '/video_uploads/' + self.encoded_file
                    delivered = True
            else:
                delivered = self.AWS_UPLOAD()
            return delivered

        elif self.encode_query.encode_destination.destination_nick == 'YT1':
            self.YOUTUBE_SFTP()

        elif self.encode_query.encode_destination.destination_nick == 'YTR':
            self.YOUTUBE_SFTP(review=True)

        else:
            """
            Throw error
            """
            LOGGER.error('[DELIVERY] No method')
            return

    def AWS_UPLOAD(self):
        """
        TODO: Let's make this workflow simpler, we can get a duration
        from the hotstore url, check and delete if needed

        For now, old style workflow with checks and deletes at end
        """
        if not self.video_query.inst_class.s3_proc:
            return False

        if self._S3_UPLOAD() is False:
            return False

        # edx_s3_endpoint_url lets a non-AWS S3 (LocalStack) serve the deliverable URL it validates
        endpoint_base = self.auth_dict.get('edx_s3_endpoint_url') or \
            'https://{}.s3.amazonaws.com'.format(self.auth_dict['edx_s3_endpoint_bucket'])
        self.endpoint_url = '/'.join((endpoint_base, self.encoded_file))
        return True

    def _S3_UPLOAD(self):
        """
        Upload deliverable to the endpoint bucket (auto multipart via boto3).
        """
        try:
            client = s3_client()
            upload_file(
                client,
                os.path.join(self.node_work_directory, self.encoded_file),
                self.auth_dict['edx_s3_endpoint_bucket'],
                os.path.basename(self.encoded_file),
                acl='public-read',
                content_disposition='attachment',
                multipart_threshold=self.auth_dict['multi_upload_barrier'],
                multipart_chunksize=5 * 1024 * 1024,
            )
            return True
        except S3Error:
            LOGGER.error('[DELIVERY] s3 Connection/upload Error')
            return False

    def cielo24_transcription_flow(self, encoded_file):
        """
        Cielo24 transcription flow.

        Arguments:
            encoded_file (str): name of encoded file to construct video url
        """
        org = extract_course_org(self.video_proto.platform_course_url[0])

        try:
            api_key = TranscriptCredentials.objects.get(org=org, provider=self.video_query.provider).api_key
        except TranscriptCredentials.DoesNotExist:
            LOGGER.warn('[DELIVERY] Unable to find cielo24 api_key for org=%s', org)
            return None

        s3_video_url = build_url(
            self.auth_dict['s3_base_url'],
            self.auth_dict['edx_s3_endpoint_bucket'],
            encoded_file
        )

        callback_base_url = build_url(
            self.auth_dict['veda_base_url'],
            reverse(
                'cielo24_transcript_completed',
                args=[self.auth_dict['transcript_provider_request_token']]
            )
        )

        # update transcript status for video.
        val_api_client = VALAPICall(video_proto=None, val_status=None)
        utils.update_video_status(
            val_api_client=val_api_client,
            video=self.video_query,
            status=TranscriptStatus.IN_PROGRESS
        )

        cielo24 = Cielo24Transcript(
            self.video_query,
            org,
            api_key,
            self.video_query.cielo24_turnaround,
            self.video_query.cielo24_fidelity,
            self.video_query.preferred_languages,
            s3_video_url,
            callback_base_url,
            self.auth_dict['cielo24_api_base_url'],
        )
        cielo24.start_transcription_flow()

    def start_3play_transcription_process(self, encoded_file):
        """
        3PlayMedia Transcription Flow

        Arguments:
            encoded_file (str): name of encoded file to construct video url
        """
        try:
            # Picks the first course from the list as there may be multiple
            # course runs in that list (i.e. all having the same org).
            org = extract_course_org(self.video_proto.platform_course_url[0])
            transcript_secrets = TranscriptCredentials.objects.get(org=org, provider=self.video_query.provider)

            # update transcript status for video.
            val_api_client = VALAPICall(video_proto=None, val_status=None)
            utils.update_video_status(
                val_api_client=val_api_client,
                video=self.video_query,
                status=TranscriptStatus.IN_PROGRESS
            )

            # Initialize 3playMedia client and start transcription process
            s3_video_url = build_url(
                self.auth_dict['s3_base_url'],
                self.auth_dict['edx_s3_endpoint_bucket'],
                encoded_file
            )
            callback_url = build_url(
                self.auth_dict['veda_base_url'],
                reverse(
                    '3play_media_callback',
                    args=[self.auth_dict['transcript_provider_request_token']]
                ),
                # Additional attributes that'll come back with the callback
                org=org,
                edx_video_id=self.video_query.studio_id,
                lang_code=self.video_query.source_language,
            )
            three_play_media = ThreePlayMediaClient(
                org=org,
                video=self.video_query,
                media_url=s3_video_url,
                api_key=transcript_secrets.api_key,
                api_secret=transcript_secrets.api_secret,
                callback_url=callback_url,
                turnaround_level=self.video_query.three_play_turnaround,
                three_play_api_base_url=self.auth_dict['three_play_api_base_url'],
            )
            three_play_media.generate_transcripts()

        except TranscriptCredentials.DoesNotExist:
            LOGGER.warning(
                '[DELIVERY] : Transcript preference is not found for provider=%s, video=%s',
                self.video_query.provider,
                self.video_query.studio_id,
            )

    def YOUTUBE_SFTP(self, review=False):
        if self.video_query.inst_class.yt_proc is False:
            if self.video_query.inst_class.review_proc is False:
                LOGGER.error(
                    '[DELIVERY] {id} : Youtube called, youtube processing off'.format(id=self.video_proto.veda_id)
                )
                return

        DY = DeliverYoutube(
            veda_id=self.video_query.edx_id,
            encode_profile=self.encode_profile
        )
        DY.upload()
