# SPDX-License-Identifier: GPL-3.0-only
"""Exact plain Unity textures in the installed Future Radio edition."""

from .coffee2_stream_package import Coffee2StreamPackage
from .naninovel_texture import NaninovelBlockTexture, NaninovelTextureLayout
from scriptneko.sdk import GameAssetError


UNITY = '2021.2.11f1'


class FutureRadioTextureLayout(NaninovelTextureLayout):
    unity_version = UNITY


class FutureRadioTextures(FutureRadioTextureLayout, Coffee2StreamPackage):
    codec_id = 'vn_unity_container:future-radio-loose-textures'
    unity_versions = (UNITY,)

    def inline_tail(self, source, offset, count):
        if count == 16:
            tail = self.serialized.read(source, offset, count)
            return tail if tail == bytes(16) else None
        return super().inline_tail(source, offset, count)


class FutureRadioImage(FutureRadioTextureLayout, NaninovelBlockTexture):
    @staticmethod
    def validate_tail(tail):
        if (len(tail) > 7 and len(tail) != 16) or any(tail):
            raise GameAssetError('variant', 'Unknown Future Radio inline texture suffix')


class FutureRadioRaw(FutureRadioImage):
    codec_id = 'vn_unity_container:future-radio-texture2d-raw'
    variant = 'future-radio-texture2d-raw-inline-v1'
    family = 'raw'


class FutureRadioBc1(FutureRadioImage):
    codec_id = 'vn_unity_container:future-radio-texture2d-bc1'
    variant = 'future-radio-texture2d-bc1-palette-v1'
    family = 'bc1'


class FutureRadioBc3(FutureRadioImage):
    codec_id = 'vn_unity_container:future-radio-texture2d-bc3'
    variant = 'future-radio-texture2d-bc3-palette-v1'
    family = 'bc3'
