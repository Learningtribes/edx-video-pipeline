#!/usr/bin/env python3
"""Queue routing contract (plan section 7.3, step 8a). Stdlib only; run on the host:

    python3 docker/py313/contract/queue_routing.py

Needs the veda-py313 stack up with the deliver profile. It publishes through the real publisher
code in each repository and reads the broker and the consumers' logs to see where the message
went. Task ids and queue names are printed so the run is its own evidence.
"""
import base64
import json
import subprocess
import time
import unittest
import urllib.request
import uuid

WEB = 'veda-py313-veda-web-1'
ENCODE = 'veda-py313-veda-encode-1'
DELIVER = 'veda-py313-veda-deliver-1'
RABBIT = 'veda-py313-rabbitmq-1'
MGMT = 'http://localhost:15672/api'
AUTH = 'Basic ' + base64.b64encode(b'veda:veda').decode()

PIPELINE_CFG = 'from VEDA.utils import get_config; c = get_config(); '
WORKER_CFG = 'from video_worker.utils import get_config; c = get_config(); '


def run_in(container, code, workdir):
    out = subprocess.run(
        ['docker', 'exec', '-w', workdir, '-e', 'PYTHONPATH=' + workdir, container, 'python', '-c', code],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip().splitlines()[-1]


def in_web(code):
    return run_in(WEB, code, '/edx/app/veda-pipeline')


def in_encode(code):
    return run_in(ENCODE, code, '/edx/app/veda-worker')


def mgmt(path):
    request = urllib.request.Request(MGMT + path, headers={'Authorization': AUTH})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def container_ips(container):
    """All IPv4 addresses on the container.

    With docker-compose.lms.yml the encode/deliver containers join a second network, so a single
    ``range`` template concatenates two addresses with no separator and never matches RabbitMQ's
    ``peer_host``. Match against every address instead.
    """
    raw = subprocess.run(
        ['docker', 'inspect', '-f',
         '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}', container],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return {part for part in raw.split() if part}


def consumed_queues(container):
    ips = container_ips(container)
    names = {
        c['queue']['name'] for c in mgmt('/consumers')
        if c['channel_details']['peer_host'] in ips
    }
    return {n for n in names if not n.endswith('.celery.pidbox')}  # Celery's own remote-control queue


def logs(container):
    out = subprocess.run(['docker', 'logs', container], capture_output=True, text=True)
    return out.stdout + out.stderr


def wait_for_log(container, needle, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if needle in logs(container):
            return True
        time.sleep(1)
    return False


def queue_state(name):
    queue = mgmt('/queues/%2F/' + name)
    return queue['messages'], queue['messages_unacknowledged']


class QueueRouting(unittest.TestCase):
    def test_every_consumed_queue_is_one_the_publishers_use(self):
        worker_queue = in_web(PIPELINE_CFG + "print(c['celery_worker_queue'].strip())")
        deliver_queue = in_encode(WORKER_CFG + "print(c['celery_deliver_queue'])")
        heal_queue = in_web(PIPELINE_CFG + "print(c['celery_heal_queue'])")
        print('\n  publisher queues: encode={!r} deliver={!r} heal={!r}'.format(
            worker_queue, deliver_queue, heal_queue))
        self.assertEqual(consumed_queues(ENCODE), {worker_queue})
        self.assertEqual(consumed_queues(DELIVER), {deliver_queue, heal_queue})

    def test_no_queue_name_carries_quotes_or_whitespace(self):
        names = [q['name'] for q in mgmt('/queues')]
        print('\n  broker queues:', names)
        self.assertEqual([n for n in names if n != n.strip(' "\'')], [])

    def test_task_names_are_identical_in_both_repositories(self):
        wanted = '["supervisor_deliver", "worker_encode"]'
        pipeline = in_web("import json; from control.celeryapp import app; "
                          "print(json.dumps(sorted(n for n in app.tasks if n in ('worker_encode', 'supervisor_deliver'))))")
        worker = in_encode("import json; from video_worker.celeryapp import app; "
                           "print(json.dumps(sorted(n for n in app.tasks if n in ('worker_encode', 'supervisor_deliver'))))")
        self.assertEqual((pipeline, worker), (wanted, wanted))

    def test_encode_task_from_the_pipeline_publisher_reaches_only_the_encode_worker(self):
        video_id = 'contract8a-' + uuid.uuid4().hex[:8]
        task_id = in_web(
            PIPELINE_CFG + 'from control import celeryapp; '
            "r = celeryapp.worker_task_fire.apply_async(('{}', 'desktop_mp4', 'job8a'), "
            "queue=c['celery_worker_queue'].strip()); print(r.id)".format(video_id))
        print('\n  worker_encode task', task_id, 'for', video_id)
        self.assertTrue(wait_for_log(ENCODE, 'Task worker_encode[{}]'.format(task_id)))
        self.assertNotIn(task_id, logs(DELIVER))
        self.assertTrue(wait_for_log(ENCODE, 'Task worker_encode[{}] succeeded'.format(task_id)))
        deadline = time.time() + 60
        while time.time() < deadline and queue_state('encode_worker') != (0, 0):
            time.sleep(1)
        self.assertEqual(queue_state('encode_worker'), (0, 0))

    def test_deliver_task_from_the_worker_publisher_reaches_only_the_deliver_consumer(self):
        video_id = 'contract8a-' + uuid.uuid4().hex[:8]
        task_id = in_encode(
            WORKER_CFG + 'from video_worker.celeryapp import deliverable_route; '
            "r = deliverable_route.apply_async(('{}', 'desktop_mp4'), "
            "queue=c['celery_deliver_queue']); print(r.id)".format(video_id))
        print('\n  supervisor_deliver task', task_id, 'for', video_id)
        self.assertTrue(wait_for_log(DELIVER, 'Task supervisor_deliver[{}]'.format(task_id)))
        self.assertNotIn(task_id, logs(ENCODE))
        # The video does not exist, so the delivery run may fail; what matters here is that it
        # was consumed and acknowledged by the deliver consumer, not left on the broker.
        deadline = time.time() + 30
        while time.time() < deadline and queue_state('deliver_worker') != (0, 0):
            time.sleep(1)
        self.assertEqual(queue_state('deliver_worker'), (0, 0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
