"""Mount the exact Root Double archive and scene format."""
from .sdk_candidate import RootDoubleArchive, RootDoubleScene

def setup(context):
    context.register_archive_codec(RootDoubleArchive())
    context.register_format(RootDoubleScene())
