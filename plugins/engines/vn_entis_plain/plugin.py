# SPDX-License-Identifier: GPL-3.0-only
"""Register the qualified plain Entis assets."""
from .bmf import BmfPolishGlyphs
from .eri_animation import EriIndicatorAnimation
from .eri_gamma import EriGamma, EriLossless
from .eri_title_tiles import EriTitleTiles
from .eri_two_frames import EriTwoFrames
from .event_noa import EventImage, EventNoa
from .nested_noa import NestedNoa
from .noa import NoaArchive
from .xscript import StudyXScript


def setup(context):
    context.register_archive_codec(NoaArchive())
    context.register_archive_codec(EventNoa())
    context.register_image_codec(EventImage())
    context.register_archive_codec(NestedNoa())
    context.register_image_codec(BmfPolishGlyphs())
    context.register_image_codec(EriGamma())
    context.register_image_codec(EriLossless())
    context.register_image_codec(EriTwoFrames())
    context.register_image_codec(EriTitleTiles())
    context.register_image_codec(EriIndicatorAnimation())
    context.register_format(StudyXScript())

