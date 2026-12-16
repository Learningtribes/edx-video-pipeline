# VEDA F/E Views

import base64
import datetime
import hashlib
import hmac
import json
import uuid
from datetime import timedelta

from django.http import HttpResponse, HttpResponseRedirect
from django.template import loader

from frontend.abvid_validate import create_record, send_to_pipeline, validate_incoming
from frontend.course_validate import VEDACat
from frontend.frontend_env import *  # noqa: F401,F403
from VEDA.utils import get_config

"""
Here's the links for the main Page
:::
"""
links = {
    'VEDA_CAT': '../../cat/',
    'Upload Page': '../../upload/',
}


def index(request):
    if not request.user.is_authenticated:
        auth = 'NO'
        linkers = ''
    else:
        auth = 'YES'
        linkers = links
    template = loader.get_template('index.html')
    return HttpResponse(template.render({
        'links': linkers,
        'auth': auth,
    }, request))


def input_form(request):
    """
    Course Addition Tool Endpoints
    """
    if not request.user.is_authenticated:
        return HttpResponseRedirect('/admin/login/?next=%s' % request.path)

    VC1 = VEDACat()
    VC1.institution_list()

    inst_list = json.dumps(VC1.inst_list)

    template = loader.get_template('course_form.html')
    return HttpResponse(template.render({
        'institution_list': inst_list,
    }, request))


def institution_name(request):
    if request.method == 'POST' and request.POST['input_text'] != 'NEWINST':
        inst_code = request.POST['input_text']
        VC1 = VEDACat(inst_code=inst_code)
        institution_name = VC1.institution_name()

    else:
        institution_name = ''

    return HttpResponse(
        json.dumps(institution_name),
        content_type="application/json"
    )


def inst_id_validate(request):
    if request.method == 'POST':
        inst_code = request.POST.get('input_text') or request.POST.get('inst_code')
        VC1 = VEDACat(inst_code=inst_code)
        return_text = VC1.institution_code_validate()

    else:
        return_text = False

    return HttpResponse(
        json.dumps(return_text),
        content_type="application/json"
    )


def institution_data(request):
    if request.method == 'POST':
        inst_code = request.POST.get('input_text') or request.POST.get('inst_code')
        VC1 = VEDACat(inst_code=inst_code)
        return_text = VC1.institution_data()

    else:
        return_text = ''

    return HttpResponse(
        json.dumps(return_text),
        content_type="application/json"
    )


def new_institution(request):
    if request.method == 'POST':
        VC1 = VEDACat()
        for k, v in request.POST.items():
            setattr(VC1, k, v)
        return_text = VC1.new_institution()

    else:
        return_text = False

    return HttpResponse(
        json.dumps(return_text),
        content_type="application/json"
    )


def course_id_validate(request):
    if request.method == 'POST':
        VC1 = VEDACat()
        for k, v in request.POST.items():
            setattr(VC1, k, v)
        return_text = VC1.course_id_validate()

    else:
        return_text = False

    return HttpResponse(
        json.dumps(return_text),
        content_type="application/json"
    )


def course_add(request):
    if request.method == 'POST':
        VC1 = VEDACat()
        for k, v in request.POST.items():
            setattr(VC1, k, v)
        return_text = VC1.course_add()

    else:
        return_text = False

    return HttpResponse(
        json.dumps(return_text),
        content_type="application/json"
    )


def upload_alpha_1(request):
    """
    Generate a browser S3 POST policy for staff uploads.
    """
    auth_dict = get_config()

    policy_expiration = datetime.datetime.utcnow() + timedelta(hours=24)
    policy_exp = str(policy_expiration).replace(' ', 'T').split('.')[0] + 'Z'

    policy_document = (
        '{"expiration": "' + policy_exp + '", '
        '"conditions": [ '
        '{"bucket": "' + auth_dict['veda_upload_bucket'] + '"}, '
        '["starts-with", "$key", ""], '
        '{"acl": "private"}, '
        '{"success_action_redirect": "../upload_success/"}, '
        '["starts-with", "$Content-Type", ""], '
        '["content-length-range", 0, 500000000000] '
        '] '
        '}'
    )

    abvid_serial = uuid.uuid1().hex[0:10]
    policy = base64.b64encode(policy_document.encode('utf-8')).decode('ascii')

    signature = base64.b64encode(hmac.new(
        auth_dict['veda_secret_access_key'].encode('utf-8'),
        policy.encode('utf-8'),
        hashlib.sha1
    ).digest()).decode('ascii')
    template = loader.get_template('upload_video.html')

    return HttpResponse(template.render({
        'policy': policy,
        'signature': signature,
        'abvid_serial': abvid_serial,
        'access_key': auth_dict['veda_access_key_id'],
        'upload_bucket': auth_dict['veda_upload_bucket'],
    }, request))


def upload_success(request):
    template = loader.get_template('upload_success.html')
    return HttpResponse(template.render({}, request))


def about_input(request):

    if request.method == 'POST':
        upload_data = {}

        if 'success' in request.POST:
            upload_data['abvid_serial'] = request.POST['abvid_serial']
            upload_data['success'] = request.POST['success']

            goahead = send_to_pipeline(upload_data)

        elif 'orig_filename' in request.POST:
            upload_data['abvid_serial'] = request.POST['abvid_serial']
            upload_data['orig_filename'] = request.POST['orig_filename']
            upload_data['goahead'] = False

            goahead = validate_incoming(upload_data=upload_data)

        else:
            upload_data['abvid_serial'] = request.POST['abvid_serial']
            upload_data['pm_email'] = request.POST['pm_email']
            upload_data['studio_url'] = request.POST['studio_url']
            upload_data['course_name'] = request.POST['course_name']

            goahead = create_record(upload_data=upload_data)

    else:
        goahead = False

    return HttpResponse(
        json.dumps(goahead),
        content_type="application/json"
    )
