"""Plain source, native MGSC and loose raster codecs."""
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec
from .compiled import MGScriptCompiled
from .interface import MGScriptInterface
from .scenario import MGScriptSource
from .rei_self_identified import SelfIdentifiedRei


def setup(context):
    context.register_format(MGScriptSource())
    context.register_format(MGScriptCompiled())
    context.register_format(MGScriptInterface())
    context.register_format(SelfIdentifiedRei())
    context.register_archive_codec(SingleFileArchiveCodec('vn_mgscript:loose', version='1.0.0'))
    context.register_image_codec(RasterImageCodec('vn_mgscript:raster', version='1.0.0'))
