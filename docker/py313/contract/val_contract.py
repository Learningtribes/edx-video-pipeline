#!/usr/bin/env python3
"""VAL contract against the local LMS (plan section 7.3, step 8b; B6). Stdlib only; run on the host:

    python3 docker/py313/contract/val_contract.py [http://localhost:18100]

Checks the token the platform issues to VEDA and a real VAL write. The token payload mirrors
VEDA's control/veda_val.py val_tokengen() field for field (password grant, token_type=jwt). The
VAL calls use the same URLs and `Authorization: JWT <token>` header VEDA uses. Credentials come from
docker/py313/instance_config.yaml, the same file the VEDA containers read.

Runs from the host because the local LMS only accepts localhost-style Host headers; a container
request to host.docker.internal is rejected with 400 (DisallowedHost).
"""
import json
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

INSTANCE_CONFIG = pathlib.Path(__file__).resolve().parent.parent / 'instance_config.yaml'
KEYS = ('val_client_id', 'val_secret_key', 'val_username', 'val_password', 'global_timeout')
RESULTS = []


def check(name, passed, detail=''):
    RESULTS.append((name, bool(passed)))
    print('{status} {name} {detail}'.format(status='PASS' if passed else 'FAIL', name=name, detail=detail).rstrip())


def load_credentials():
    text = INSTANCE_CONFIG.read_text()
    values = {}
    for key in KEYS:
        match = re.search(r'^{key}:\s*"?([^"\n]*)"?\s*$'.format(key=key), text, re.MULTILINE)
        if not match:
            raise SystemExit('missing {} in {}'.format(key, INSTANCE_CONFIG))
        values[key] = match.group(1)
    values['global_timeout'] = int(values['global_timeout'])
    return values


def request(method, url, headers=None, body=None, timeout=30):
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else urllib.parse.urlencode(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read().decode(errors='replace')
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors='replace')


def token_payload(creds, token_type=True):
    payload = {
        'grant_type': 'password',
        'client_id': creds['val_client_id'],
        'client_secret': creds['val_secret_key'],
        'username': creds['val_username'],
        'password': creds['val_password'],
    }
    if token_type:
        payload['token_type'] = 'jwt'
    return payload


def main():
    lms = (sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:18100').rstrip('/')
    token_url = lms + '/oauth2/access_token'
    val_url = lms + '/api/val/v0/videos'
    creds = load_credentials()
    timeout = creds['global_timeout']

    status, body = request('POST', token_url, body=token_payload(creds), timeout=timeout)
    token = {}
    if status == 200:
        token = json.loads(body)
    check('token request accepted', status == 200, 'status={}'.format(status))
    check('token_type is JWT', str(token.get('token_type', '')).lower() == 'jwt',
          'token_type={}'.format(token.get('token_type')))
    access = token.get('access_token', '')
    check('access token has JWT structure', len(access.split('.')) == 3)
    if not access:
        return finish()

    auth = {'Authorization': 'JWT ' + access, 'Content-Type': 'application/json'}
    edx_video_id = 'veda-8b-' + uuid.uuid4().hex[:12]

    status, _ = request('GET', val_url + '/' + edx_video_id, headers=auth, timeout=timeout)
    check('VAL lookup of a new id returns 404 (not 401/403)', status == 404, 'status={}'.format(status))

    video = {
        'client_video_id': 'VEDA 8b contract',
        'duration': 3.0,
        'edx_video_id': edx_video_id,
        'courses': [],
        'encoded_videos': [],
        'status': 'upload',
    }
    status, body = request('POST', val_url + '/', headers=auth, body=json.dumps(video).encode(), timeout=timeout)
    check('VAL create accepted (2xx)', 200 <= status < 300, 'status={} body={}'.format(status, body[:200]))

    status, body = request('GET', val_url + '/' + edx_video_id, headers=auth, timeout=timeout)
    readback = json.loads(body) if status == 200 else {}
    check('VAL read-back returns the created video', readback.get('edx_video_id') == edx_video_id,
          'status={}'.format(status))

    # edxval reads only the `JWT` prefix; a `Bearer` header is treated as no credentials at all.
    status, _ = request('GET', val_url + '/' + edx_video_id, headers={'Authorization': 'Bearer ' + access},
                        timeout=timeout)
    check('Bearer prefix is not accepted by VAL (VEDA must send JWT)', status == 401, 'status={}'.format(status))

    status, body = request('POST', token_url, body=token_payload(creds, token_type=False), timeout=timeout)
    opaque = json.loads(body).get('access_token', '') if status == 200 else ''
    if opaque:
        status, _ = request('GET', val_url + '/' + edx_video_id,
                            headers={'Authorization': 'JWT ' + opaque}, timeout=timeout)
        check('opaque (non-JWT) token is rejected by VAL', status in (401, 403), 'status={}'.format(status))
    else:
        check('negative control: password grant without token_type', False, 'status={}'.format(status))

    return finish()


def finish():
    failed = [name for name, passed in RESULTS if not passed]
    print('RESULT: {passed}/{total} passed'.format(passed=len(RESULTS) - len(failed), total=len(RESULTS)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
