"""Local plain text registration; profiles are separate data packages."""
from scriptneko.sdk import SingleFileArchiveCodec

from .scenario import PlainGmd2


def setup(context):
    context.register_format(PlainGmd2())
    context.register_archive_codec(SingleFileArchiveCodec('vn_mt_gmd:loose', version='1.0.0'))
