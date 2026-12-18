"""
Pytest bootstrap for the Python 3.13 VEDA pipeline suite.
"""

import os

import pytest


@pytest.fixture(scope='session', autouse=True)
def _veda_test_config_env():
    """Point get_config() at test_config.yaml for the whole suite."""
    previous = os.environ.get('VIDEO_PIPELINE_CFG')
    os.environ['VIDEO_PIPELINE_CFG'] = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        'test_config.yaml',
    )
    yield
    if previous is None:
        os.environ.pop('VIDEO_PIPELINE_CFG', None)
    else:
        os.environ['VIDEO_PIPELINE_CFG'] = previous
