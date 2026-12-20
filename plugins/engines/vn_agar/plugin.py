"""Register independent raw containers and fixed-byte LIN2 literal spans."""
from .batch_archive import BatchedAgarWadCodec
from .direct_icns import Danganronpa2DirectIcns
from .dr2_lins_mirror_wad import Dr2MirrorAgar
from .dr2_localization import Dr2Localization
from .dr2_named_lin import Dr2NamedLin
from .dr2_tga import Danganronpa2Tga
from .direct_icons import Danganronpa2DirectIcons
from .pak_frames import Dr2PakFrames
from .lin_text import Lin2FixedText
from .pak import DanganPakCodec


def setup(context):
    context.register_archive_codec(BatchedAgarWadCodec())
    context.register_archive_codec(DanganPakCodec())
    context.register_format(Lin2FixedText())
    context.register_format(Dr2NamedLin())
    context.register_image_codec(Danganronpa2Tga())
    context.register_image_codec(Dr2PakFrames(DanganPakCodec()))
    context.register_image_codec(Danganronpa2DirectIcons())
    context.register_archive_codec(Dr2MirrorAgar())
    context.register_image_codec(Danganronpa2DirectIcns())
    context.register_format(Dr2Localization())
