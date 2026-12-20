"""Plain PC ARC container only; inner formats and game profiles are separate."""
from .archive import Arc7Codec


def setup(context):
    context.register_archive_codec(Arc7Codec())
