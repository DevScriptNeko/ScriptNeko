"""Opt-in codecs for plain review files, Amaterasu assets and standalone images."""
from .ami import AmiArchive
from .atlas import AtlasFormat
from .cr6ti import Cr6TiImage
from .crip008 import Crip008Image
from .grp import GrpImage
from .legacy import LegacyImage
from .mlt import MltFormat
from .review import ChapterReviewFormat
from .scr import ScrFormat


def setup(context):
    context.register_archive_codec(AmiArchive())
    context.register_format(ScrFormat())
    context.register_format(MltFormat())
    context.register_format(ChapterReviewFormat())
    context.register_format(AtlasFormat())
    context.register_image_codec(GrpImage())
    context.register_image_codec(Cr6TiImage())
    context.register_image_codec(Crip008Image())
    context.register_image_codec(LegacyImage())
