#!/usr/bin/env python
"""
This is a cheapo way to get a pager (using SES)

"""

import argparse
import logging
import os
import resource
import sys
import time

from django.db import reset_queries

from control.control_env import WORK_DIRECTORY

project_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_path not in sys.path:
    sys.path.append(project_path)

import django
django.setup()

from control.veda_file_discovery import FileDiscovery

LOGGER = logging.getLogger(__name__)
# TODO: Remove this temporary logging to stdout
logging.basicConfig(stream=sys.stdout, level=logging.INFO)


class DaemonCli(object):

    def __init__(self):
        self.args = None
        self.ingest = False

    def get_args(self):
        parser = argparse.ArgumentParser()
        parser.usage = '''
        {cmd} -ingest IngestDaemon
        [-i]
        Use --help to see all options.
        '''.format(cmd=sys.argv[0])

        parser.add_argument(
            '-i', '--ingest',
            help='Activate alerted ingest daemon',
            action='store_true'
        )

        self.args = parser.parse_args()
        self.ingest = self.args.ingest

    def run(self):
        if self.ingest is True:
            self.ingest_daemon()

    def ingest_daemon(self):
        x = 0
        while True:
            FD = FileDiscovery(
                node_work_directory=WORK_DIRECTORY
            )

            FD.discover_studio_ingested_videos()
            reset_queries()
            x += 1
            if x >= 100:
                LOGGER.info('Memory usage: %s (kb)' % resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
                x = 0
            time.sleep(20)


def main():

    DC = DaemonCli()
    DC.get_args()
    DC.run()


if __name__ == '__main__':
    sys.exit(main())