# SPDX-License-Identifier: GPL-3.0-only
"""Register plain FVP native formats."""
from scriptneko.sdk import SingleFileArchiveCodec
from .ani_cursor import IndexedAni
from .hzc import HzcCodec
from .bin import FvpBin
from .hcb_paired import HcbPaired
from .hcb_complete import HcbNativeMessages


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_fvp_plain:loose', version='1.0.0'))
    context.register_archive_codec(FvpBin())
    context.register_image_codec(HzcCodec())
    context.register_format(HcbPaired())
    context.register_format(HcbNativeMessages())
    context.register_image_codec(IndexedAni())
