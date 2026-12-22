"""
Get a list of needed encodes from VEDA

* Protected against extant URLs *

"""

from control.control_env import *  # noqa: F401,F403
from VEDA.utils import get_config


class VedaEncode(object):

    """
    This should create a scrubbed list of encode profiles for processing
    --NOTE: post-review processing should take place on the mediateam node

    """
    def __init__(self, course_object, **kwargs):
        self.course_object = course_object
        self.encode_list = set()
        self.overencode = kwargs.get('overencode', False)
        self.veda_id = kwargs.get('veda_id', None)

        config_data = get_config()
        self.encode_dict = config_data['encode_dict']

    def determine_encodes(self):
        """
        Determine which encodes are needed via course-based workflow for video.
        """
        self.match_profiles()

        for encode in self.encode_list.copy():
            try:
                encode_queryset = Encode.objects.filter(product_spec=encode)
                if encode_queryset.exists():
                    if not encode_queryset.first().profile_active:
                        self.encode_list.remove(encode)
                else:
                    self.encode_list.remove(encode)
            except AttributeError:
                continue

        self.query_urls()

        if len(self.encode_list) <= 0:
            return

        return self.encode_list.copy()

    def match_profiles(self):
        for key, entry in self.encode_dict.items():
            if getattr(self.course_object, key, False) is True:
                for e in entry:
                    self.encode_list.add(e)

    def query_urls(self):
        """
        To allow the healing process & legacy imports
        protection against double encoding -- will take a kwarg to
        check against this 'overencode' / in case of a total redo
        """
        if self.overencode is True:
            return None
        if self.veda_id is None:
            return None

        for l in self.encode_list.copy():
            try:
                url_query = URL.objects.filter(
                    videoID=Video.objects.filter(edx_id=self.veda_id).latest(),
                    encode_profile=Encode.objects.get(product_spec=l.strip())
                )
                if len(url_query) > 0:
                    self.encode_list.remove(l)
            except AttributeError:
                continue