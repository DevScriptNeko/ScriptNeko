# SPDX-License-Identifier: GPL-3.0-only
"""Register the qualified FLOWERS formats."""
from scriptneko.sdk import RasterImageCodec

from .flowers_spring_opening import FlowersSpringOpening, FlowersSpringOpeningV2, FlowersSpringOpeningV3, FlowersSpringOpeningV4
from .flowers_summer_opening import FlowersSummerOpening
from .iga import IgaArchive
from .scenes import FlowersScript


def setup(context):
    context.register_archive_codec(IgaArchive())
    context.register_archive_codec(FlowersSpringOpening())
    context.register_archive_codec(FlowersSpringOpeningV2())
    context.register_archive_codec(FlowersSpringOpeningV3())
    context.register_archive_codec(FlowersSpringOpeningV4())
    context.register_archive_codec(FlowersSummerOpening())
    context.register_image_codec(RasterImageCodec('vn_innocent_grey:raster', version='1.0.0'))
    context.register_format(FlowersScript())
    from .summer_channels import SummerVoiceChannels
    context.register_format(SummerVoiceChannels())
    from .summer_history import SummerHistory
    context.register_format(SummerHistory())
