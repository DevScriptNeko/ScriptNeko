"""Register the standard opaque outer HFA container, no inner transforms."""
from .archive import HunexHfaCodec


def setup(context):
    context.register_archive_codec(HunexHfaCodec())
