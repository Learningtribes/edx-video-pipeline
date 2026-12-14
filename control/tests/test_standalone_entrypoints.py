"""Process entry points that run outside pytest-django, where nothing has called django.setup()."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
from unittest import mock

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.mark.parametrize('module', ['control.control_env', 'frontend.frontend_env'])
def test_env_modules_import_in_a_fresh_interpreter(module):
    """They used to read `django.apps` off a bare `import django`, which Django 5 does not provide."""
    result = subprocess.run(
        [sys.executable, '-c', 'import ' + module],
        cwd=REPO_ROOT, capture_output=True, text=True,
        env={**os.environ, 'DJANGO_SETTINGS_MODULE': 'VEDA.settings.test', 'PYTHONPATH': REPO_ROOT},
    )
    assert result.returncode == 0, result.stderr


def _load_bin(name):
    loader = importlib.machinery.SourceFileLoader('veda_bin_' + name, os.path.join(REPO_ROOT, 'bin', name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_deliver_starts_celery_5_with_an_argument_list():
    deliver = _load_bin('deliver')
    config = {'celery_threads': 2, 'celery_deliver_queue': 'deliver_worker', 'celery_heal_queue': 'heal_queue'}

    with mock.patch.object(deliver, 'get_config', return_value=config), \
            mock.patch.object(deliver.subprocess, 'run') as run:
        deliver.DeliverCli().run()

    argv = run.call_args.args[0]
    assert argv[1:3] == ['-m', 'celery']
    assert argv[argv.index('-A') + 1] == 'control.celeryapp:app'
    assert argv[argv.index('-Q') + 1] == 'deliver_worker,heal_queue'
    assert '--concurrency=2' in argv
    assert run.call_args.kwargs.get('shell') is None


@pytest.mark.parametrize('name, flag', [('ingest', '-i'), ('youtubecallback', '-y')])
def test_daemon_launchers_run_loop_with_an_argument_list(name, flag):
    """os.system with a joined string was the pre-existing form; the loop must start without a shell."""
    module = _load_bin(name)
    cli = module.IngestCli() if name == 'ingest' else module.YoutubeCallbackCli()
    cli.course_id = None  # set by argument parsing in the real entry point

    with mock.patch.object(module.subprocess, 'run') as run, mock.patch.object(module, 'EmailAlert'):
        cli.run()

    assert run.call_args.args[0] == [sys.executable, os.path.join(REPO_ROOT, 'bin', 'loop.py'), flag]
    assert run.call_args.kwargs.get('shell') is None
