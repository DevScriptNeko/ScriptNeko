"""Register the exact Root Double Windows codecs."""
from plugins.vn_cri_iwaihime import texture, type1
from scriptneko.sdk import SingleFileArchiveCodec
from .background_itoc import RootDoubleBackground, RootDoubleBackgroundImage
from .system_bank import RootDoubleSystemBank
from .font_type1 import RootDoubleLooseFont


class SystemColor(texture.IwaihimeImage):
    codec_id = 'vn_cri_root_double:system-xtx-rgba'


class SystemTypeOne(type1.IwaihimeTypeOne):
    codec_id = 'vn_cri_root_double:system-xtx-bgr565'


def setup(context):
    context.register_archive_codec(RootDoubleBackground())
    context.register_archive_codec(RootDoubleSystemBank())
    context.register_archive_codec(SingleFileArchiveCodec('vn_cri_root_double:loose-native-font'))
    context.register_image_codec(RootDoubleBackgroundImage())
    context.register_image_codec(RootDoubleLooseFont())
    context.register_image_codec(SystemColor())
    context.register_image_codec(SystemTypeOne())
