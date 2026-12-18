"""Seed the rows an empty VEDA database needs before any video can be encoded.

Production Ansible used to seed these via `loaddata encodes` and `create_oauth_client` on veda-web;
a new environment starts empty, so the local stack runs the same two steps. Idempotent.

The `hls` profile is switched off afterwards: it has never produced output in production and the
owner decision (plan D-G) is to port the code path but keep the profile inactive.
"""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'VEDA.settings.docker')
django.setup()

from django.contrib.auth.models import User  # noqa: E402
from django.core.management import call_command  # noqa: E402

from VEDA.utils import get_config  # noqa: E402
from VEDA_OS01.models import Encode  # noqa: E402

config = get_config()

call_command('loaddata', 'encodes')
Encode.objects.filter(product_spec='hls').update(profile_active=False)

# The legacy token hack (VEDA_OS01.api.token_finisher) attaches every token to user pk=1.
User.objects.get_or_create(pk=1, defaults={'username': 'veda-admin', 'is_staff': True, 'is_superuser': True})

# The encode worker authenticates to VEDA's REST API with these (veda_client_id / veda_secret_key).
call_command(
    'create_oauth_client',
    config['veda_client_id'],
    'confidential',
    'client-credentials',
    client_name='video-pipeline',
    client_secret=config['veda_secret_key'],
    redirect_uris=config['veda_base_url'].rstrip('/') + '/o/token',  # URLValidator rejects 'veda-web' (no TLD)
    skip_authorization=True,
)
print('seeded: encodes, hls inactive, OAuth client {}'.format(config['veda_client_id']))
