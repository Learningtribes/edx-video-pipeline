"""VAL contract through VEDA's own code, from inside a VEDA container (plan step 8b, container half).

val_contract.py proves what the LMS accepts. This proves VEDA actually sends it: the token comes
from VALAPICall.val_tokengen() and the VAL write uses the headers that class builds, over the
Docker network (docker-compose.lms.yml), not through the host. Run with the LMS config mounted:

    docker exec -i veda-py313-veda-web-1 python - < docker/py313/contract/val_from_veda.py
"""
import json
import os
import sys
import uuid

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'VEDA.settings.docker')

import django  # noqa: E402

django.setup()

import requests  # noqa: E402

from VEDA.utils import get_config  # noqa: E402
from control.veda_val import VALAPICall  # noqa: E402

RESULTS = []


def check(name, passed, detail=''):
    RESULTS.append((name, bool(passed)))
    print('{status} {name} {detail}'.format(status='PASS' if passed else 'FAIL', name=name, detail=detail).rstrip())


def main():
    config = get_config()
    timeout = config['global_timeout']
    val_api_url = config['val_api_url']
    print('LMS from instance config:', config['val_token_url'])

    call = VALAPICall(video_proto=None, val_status='upload', CONFIG_DATA=config)
    call.val_tokengen()
    check('VALAPICall.val_tokengen obtained a token', bool(call.val_token))
    check('VEDA sends the JWT prefix', bool(call.headers) and call.headers['Authorization'].startswith('JWT '))
    if not call.val_token:
        return finish()

    edx_video_id = 'veda-8b-container-' + uuid.uuid4().hex[:8]
    lookup = requests.get(val_api_url + '/' + edx_video_id, headers=call.headers, timeout=timeout)
    check('VAL lookup of a new id returns 404 (not 401/403/400)', lookup.status_code == 404,
          'status={}'.format(lookup.status_code))

    video = {'client_video_id': 'VEDA 8b container', 'duration': 3.0, 'edx_video_id': edx_video_id,
             'courses': [], 'encoded_videos': [], 'status': 'upload'}
    create = requests.post(val_api_url + '/', data=json.dumps(video), headers=call.headers, timeout=timeout)
    check('VAL create accepted (2xx)', 200 <= create.status_code < 300, 'status={}'.format(create.status_code))

    readback = requests.get(val_api_url + '/' + edx_video_id, headers=call.headers, timeout=timeout)
    check('VAL read-back returns the created video',
          readback.status_code == 200 and readback.json().get('edx_video_id') == edx_video_id,
          'status={}'.format(readback.status_code))
    return finish()


def finish():
    failed = [name for name, passed in RESULTS if not passed]
    print('RESULT: {passed}/{total} passed'.format(passed=len(RESULTS) - len(failed), total=len(RESULTS)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
