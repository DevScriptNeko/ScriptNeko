# SPDX-License-Identifier: GPL-3.0-only
"""Independent engine codecs. Edition selection lives in data-only profiles."""
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec

from .archive import SoftpalPac
from .clockwork_disjoint_shared_ge import ClockworkDisjointSharedGePac
from .clockwork_pgd_projection import ClockworkCropImage
from .clockwork_rank_png import ClockworkRankPng
from .clockwork_softpal_ge_suffix import GePreservedSuffix
from .graphics import SoftpalGraphics
from .graphics_mode2 import SoftpalGeMode2
from .clockwork_sample_text import ClockworkSampleText
from .scenario import SoftpalDialogue
from .tga import SoftpalTga


def setup(context):
    context.register_archive_codec(SoftpalPac())
    context.register_archive_codec(ClockworkDisjointSharedGePac())
    context.register_archive_codec(SingleFileArchiveCodec('vn_softpal:loose',version='1.0.0'))
    context.register_format(SoftpalDialogue())
    context.register_format(ClockworkSampleText())
    context.register_image_codec(RasterImageCodec('vn_softpal:raster'))
    context.register_image_codec(SoftpalGraphics())
    context.register_image_codec(ClockworkCropImage())
    context.register_image_codec(SoftpalTga())
    context.register_image_codec(SoftpalGeMode2())
    context.register_image_codec(GePreservedSuffix())
    host = context.host
    checkpoint = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_image_codec(ClockworkRankPng(checkpoint))
