"""
Email status updates for legacy ABVID / YouTube about-video uploads (VedaUpload rows).
"""
import boto3
from botocore.exceptions import NoCredentialsError
from django.core.exceptions import ObjectDoesNotExist

from VEDA.utils import get_config
from VEDA_OS01.models import VedaUpload

auth_dict = get_config()


def report_status(status, abvid_serial, youtube_id):
    try:
        v1 = VedaUpload.objects.filter(video_serial=abvid_serial).latest()
    except ObjectDoesNotExist:
        return

    send_email = False
    if 'Duplicate' in status or 'Corrupt' in status:
        if v1.final_report is True:
            return
        excuse = 'There has been a failure for the following reason : ' + status
        final_success = 'FAILED'
        youtube_id = ''
        VedaUpload.objects.filter(pk=v1.pk).update(
            file_complete=False,
            final_report=True,
            file_valid=False,
        )
        send_email = True
    elif 'Complete' in status:
        excuse = 'This file is complete.'
        final_success = 'SUCCESS'
        VedaUpload.objects.filter(pk=v1.pk).update(
            file_complete=True,
            final_report=True,
            file_valid=True,
            youtube_id=youtube_id,
        )
        send_email = True
    else:
        return

    if not send_email:
        return

    email_subject = 'VEDA / edX About Video Status Update : ' + final_success
    email_body = 'This is an auto generated message:\n\n'
    email_body += 'An edX partner uploaded a new about video:\n\n'
    email_body += 'STATUS : ' + excuse + '\n\n'
    if len(youtube_id) > 0:
        email_body += 'Youtube URL : https://www.youtube.com/watch?v=' + youtube_id + '\n\n'
    if v1.upload_filename is not None:
        email_body += 'Filename : ' + v1.upload_filename + '\n'
    email_body += 'Upload Date : ' + str(v1.upload_date) + '(UTC)\n'
    email_body += 'Course Title (optional) : ' + v1.client_information + '\n'
    email_body += 'Studio Course URL : ' + v1.edx_studio_url + '\n\n'
    email_body += 'Please do not reply to this email.\n\n <<EOM'

    try:
        client = boto3.client('ses', region_name='us-east-1')
    except NoCredentialsError:
        return

    client.send_email(
        Source=auth_dict['veda_noreply_email'],
        Destination={'ToAddresses': [v1.status_email, auth_dict['admin_email']]},
        Message={
            'Subject': {'Data': email_subject},
            'Body': {'Text': {'Data': email_body}},
        },
    )