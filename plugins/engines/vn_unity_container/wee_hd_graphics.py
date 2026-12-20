# SPDX-License-Identifier: GPL-3.0-only
"""Exact palette/native-size edits for WEE HD Unity 2018 textures."""
from .coffee2_stream_package import Unity2018StreamPackage
from .corpse_factory_texture import CorpseFactoryBc7
from .naninovel_texture import NaninovelBlockTexture, NaninovelTextureLayout
from .wee_hd_locale_package import WeeHdContextualTextures, _Native


UNITY = '2018.4.36f1'


class WeeLayout(NaninovelTextureLayout):
    unity_version = UNITY
    allow_bc7 = True


class WeeNativeBc1(WeeLayout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:wee-hd-texture-bc1'
    variant = 'wee-hd-texture2018-bc1-palette-v1'
    family = 'bc1'


class WeeNativeBc3(WeeLayout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:wee-hd-texture-bc3'
    variant = 'wee-hd-texture2018-bc3-palette-v1'
    family = 'bc3'


class WeeNativeBc7(WeeLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:wee-hd-texture-bc7'
    variant = 'wee-hd-texture2018-bc7-two-color-v1'


class WeeTextureStreams(WeeLayout, Unity2018StreamPackage):
    codec_id = 'vn_unity_container:wee-hd-texture-streams'
    unity_versions = (UNITY,)
    max_source = 0xffffffff
    max_group = 0x1ffffffff

    def inline_tail(self, source, offset, extent):
        if extent not in (0, 12):
            return None
        tail = self.serialized.read(source, offset, extent)
        return tail if not any(tail) else None


class _NativeWithPalette(WeeLayout, _Native):
    codec_id = 'vn_unity_container:wee-hd-contextual-palette'
    inline_tail = WeeTextureStreams.inline_tail


class WeeHdContextualPalette(WeeHdContextualTextures):
    codec_id = _NativeWithPalette.codec_id

    def __init__(self, cancellation=None):
        self.native = _NativeWithPalette(cancellation)


FORMAT_CODECS = {10: WeeNativeBc1, 12: WeeNativeBc3, 25: WeeNativeBc7}
