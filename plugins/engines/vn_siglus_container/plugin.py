"""Register only the qualified opaque Scene directory transport."""
from .archive import SceneOpaqueCodec


def setup(context):
    context.register_archive_codec(SceneOpaqueCodec())
