"""
Test settings

"""
from VEDA.settings.base import *

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': 'pipeline.db',
    }
}

FERNET_KEYS = ['test-ferent-key']

# Console-only logging so local/CI hosts without /var/tmp write access still boot.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
}