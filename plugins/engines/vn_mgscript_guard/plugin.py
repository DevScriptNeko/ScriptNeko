from scriptneko.sdk import SingleFileArchiveCodec
from .guard import GuardedMGScript


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_mgscript_guard:loose'))
    context.register_format(GuardedMGScript())
