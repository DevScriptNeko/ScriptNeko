# SPDX-License-Identifier: GPL-3.0-only
"""Admit the three exact large one-mip textures to bounded tiled views."""
from .texture import describe
from .wee3_fixed_palette_package import FixedStreams
from .wee3_hd_large_bc3_tiles import SIZE_SET, UNITY


class LargeStreams(FixedStreams):
    @classmethod
    def describe_texture(cls,prefix,unity_version,size):
        layout=describe(prefix,unity_version,size,allow_blocks=True)
        if (unity_version==UNITY and layout.native_format==12 and layout.mip_count==1
                and (layout.width,layout.height) in SIZE_SET and layout.stream_path):
            return layout
        return super().describe_texture(prefix,unity_version,size)

    @staticmethod
    def member_name(name,layout):
        if layout.native_format==12 and (layout.width,layout.height) in SIZE_SET:
            return name.removesuffix('.texture2d')+'.bc3-large.texture2d'
        return FixedStreams.member_name(name,layout)
