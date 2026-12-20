from scriptneko.sdk import RasterImageCodec

from .codec import TrailsStoryFormat
from .dds_codec import FalcomDds
from .fpac_codec import PlainFpacArchive
from .package import TrailsStoryPackage
from .dds_base_mips import FalcomDds as BaseDds
from .world_package import TrailsWorldStoryPackage
from .world_ui import TrailsWorldUiFormat
from .japanese_package import TrailsJapaneseWorldStoryPackage


def setup(context):
    context.register_archive_codec(PlainFpacArchive())
    context.register_package_codec(TrailsStoryPackage())
    context.register_image_codec(FalcomDds())
    context.register_image_codec(RasterImageCodec('vn_falcom_trails:png', version="1.0.0"))
    context.register_format(TrailsStoryFormat())
    context.register_image_codec(BaseDds())
    context.register_package_codec(TrailsWorldStoryPackage())
    context.register_package_codec(TrailsJapaneseWorldStoryPackage())
    context.register_format(TrailsWorldUiFormat())
