# SPDX-License-Identifier: GPL-3.0-only
"""Write the exact opaque 800×600 black frame of the stock Hou+ build."""

from hashlib import sha256

from .opaque import ExactBlackBC1, GEOMETRY
from plugins.vn_unity_container.exact_textures import ExactBc1TextureCodec, VARIANTS, describe, fail


HEADER_SHA256 = '256f2db726a85a615d7eca310db8e379f1afdd4e3f4398db245d767655cf1d1f'
UNITY = '2019.4.40f1'
CONFIG = {'variant': VARIANTS['bc1'], 'unity_version': UNITY}


class HouPlusOpaqueBC1(ExactBc1TextureCodec):
    codec_id = 'vn_higurashi5_exact_opaque:hou-plus-black-bc1'

    def validated_config(self, config):
        fixed = super().validated_config(config)
        if dict(fixed) != CONFIG:
            fail('config', 'Select the exact stock Hou+ BC1 frame')
        return fixed

    @staticmethod
    def describe_texture(prefix, version, size):
        layout = describe(prefix, version, size)
        geometry = (layout.width, layout.height, layout.native_format, layout.mip_count, layout.byte_count)
        if (version, layout.name, geometry, sha256(layout.prefix).hexdigest()) != (UNITY, 'black', GEOMETRY, HEADER_SHA256):
            fail('geometry', 'The reserved Hou+ black BC1 texture header differs')
        return layout

    encode_pixels = ExactBlackBC1.encode_pixels
