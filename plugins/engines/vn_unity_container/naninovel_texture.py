"""Pinned Unity 2021.3.40f1 raw and exact-palette BC projections.

SPDX-License-Identifier: GPL-3.0-only
"""
from scriptneko.sdk import GameAssetError

from .exact_textures import ExactTextureCodec, MAX_PIXELS
from .freeze import configuration
from .texture import describe

UNITY = '2021.3.40f1'


class NaninovelTextureLayout:
    unity_version = UNITY
    allow_bc7 = False

    @classmethod
    def describe_texture(cls, prefix, unity_version, size):
        if unity_version != cls.unity_version:
            raise GameAssetError('variant', 'Select the qualified Unity player version')
        layout = describe(prefix, unity_version, size, allow_blocks=True, allow_bc7=cls.allow_bc7)
        if layout.native_format in (10, 12, 25) and sum(
            max(1, layout.width >> mip) * max(1, layout.height >> mip) for mip in range(layout.mip_count)
        ) > MAX_PIXELS:
            raise GameAssetError('limit', 'Block texture exceeds its pixel budget')
        return layout

    @staticmethod
    def member_name(name, layout):
        suffix = {10: '.bc1', 12: '.bc3', 25: '.bc7'}.get(layout.native_format)
        if suffix:
            return name.removesuffix('.texture2d') + suffix + '.texture2d'
        return name


class NaninovelBlockTexture(NaninovelTextureLayout, ExactTextureCodec):
    version = '1.0.0'

    def validated_config(self, config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid Naninovel block texture configuration') from error
        if dict(safe) != {'variant': self.variant, 'unity_version': self.unity_version}:
            raise GameAssetError('config', 'Select the exact block texture variant')
        return safe

    @staticmethod
    def validate_tail(tail):
        if len(tail) > 7 or any(tail):
            raise GameAssetError('variant', 'Unknown Naninovel normalized texture suffix')


class NaninovelBc1Texture(NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:naninovel-texture2d-bc1', 'bc1'
    variant = 'naninovel-texture2d-bc1-palette-v1'


class NaninovelBc3Texture(NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:naninovel-texture2d-bc3', 'bc3'
    variant = 'naninovel-texture2d-bc3-palette-v1'
