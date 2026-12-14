#!/usr/bin/env python
"""
VEDA Environment variables

"""

import datetime
import os
import sys

import django
from django.apps import apps

# Django 4+ removed django.utils.timezone.utc
utc = datetime.timezone.utc

project_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_path not in sys.path:
    sys.path.append(project_path)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'VEDA.settings.local')

# Only call setup when imported as a standalone script helper.
if not apps.ready:
    django.setup()

from VEDA_OS01.models import Course, Institution, URL, VedaUpload, Video  # noqa: E402

"""
TERM COLORS
"""
NODE_COLORS_BLUE = '\033[94m'
NODE_COLORS_GREEN = '\033[92m'
NODE_COLORS_RED = '\033[91m'
NODE_COLORS_END = '\033[0m'

VEDA_UTCOFFSET = -4
