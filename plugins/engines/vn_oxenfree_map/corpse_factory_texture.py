"""Exact raw and BC texture variants used by Corpse Factory.

SPDX-License-Identifier: GPL-3.0-only
"""
from . import bc7
from .naninovel_texture import NaninovelBlockTexture, NaninovelTextureLayout

UNITY = '2020.3.22f1'


class CorpseFactoryTextureLayout(NaninovelTextureLayout):
    unity_version = UNITY
    allow_bc7 = True


class CorpseFactoryBlockTexture(CorpseFactoryTextureLayout, NaninovelBlockTexture):
    pass


class CorpseFactoryBc1(CorpseFactoryBlockTexture):
    codec_id, family = 'vn_unity_container:corpse-factory-bc1', 'bc1'
    variant = 'corpse-factory-texture2d-bc1-palette-v1'


class CorpseFactoryBc3(CorpseFactoryBlockTexture):
    codec_id, family = 'vn_unity_container:corpse-factory-bc3', 'bc3'
    variant = 'corpse-factory-texture2d-bc3-palette-v1'


class CorpseFactoryBc7(CorpseFactoryBlockTexture):
    codec_id, family = 'vn_unity_container:corpse-factory-bc7', 'bc7'
    variant = 'corpse-factory-texture2d-bc7-exact-v1'

    def accepts_format(self, native_format):
        return native_format == 25

    def pixels(self, raw, width, height, native_format):
        self.check()
        return bc7.decode(raw, width, height)

    def encode_pixels(self, original, width, height, pixels, native_format):
        return bc7.encode(original, width, height, pixels, self.check)
