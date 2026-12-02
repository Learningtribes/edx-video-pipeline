"""
Local django-fernet-fields replacement for Django 5.2 / Python 3.13.

Keeps the import path and ciphertext format of django-fernet-fields 0.5 so
historical migration 0003_auto_20171019_1317 and existing BLOBs stay valid.
"""
from .fields import *  # noqa: F401,F403

__version__ = '0.5+veda-py313'
