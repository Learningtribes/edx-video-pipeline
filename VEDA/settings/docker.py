"""
Settings for the local C5 docker-compose stack (Python 3.13).

Database and secrets come from environment variables so the same image
runs against compose MySQL without baking credentials into the image.
Operational S3/RabbitMQ/VAL endpoints come from VIDEO_PIPELINE_CFG
(instance_config.yaml), same path as production.
"""

import os

from VEDA.settings.base import *  # noqa: F401,F403
from VEDA.settings.utils import get_logger_config

DEBUG = True
ALLOWED_HOSTS = ['*']

SECRET_KEY = os.environ.get('VEDA_SECRET_KEY', 'docker-insecure-secret-key')
FERNET_KEYS = [os.environ.get('VEDA_FERNET_KEY', 'docker-insecure-fernet-key')]

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.environ.get('MYSQL_DATABASE', 'veda'),
        'USER': os.environ.get('MYSQL_USER', 'veda'),
        'PASSWORD': os.environ.get('MYSQL_PASSWORD', 'veda'),
        'HOST': os.environ.get('MYSQL_HOST', 'mysql'),
        'PORT': os.environ.get('MYSQL_PORT', '3306'),
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
}

LOGGING = get_logger_config(
    log_dir=os.environ.get('VEDA_LOG_DIR', '/edx/var/veda'),
    debug=DEBUG,
    dev_env=True,
    local_loglevel='DEBUG',
)

# VAL JWT trust — point at a local LMS when available (see docker/py313/README.md).
JWT_AUTH.update({
    'JWT_SECRET_KEY': os.environ.get('JWT_SECRET_KEY', 'lms-secret'),
    'JWT_ISSUER': os.environ.get('JWT_ISSUER', 'http://host.docker.internal:18000/oauth2'),
    'JWT_AUDIENCE': os.environ.get('JWT_AUDIENCE', 'lms-key'),
    'JWT_VERIFY_AUDIENCE': False,
})
