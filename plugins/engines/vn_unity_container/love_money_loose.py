# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary Unity 6 loose game resources with exact local resS carrier."""
from dataclasses import replace

from scriptneko.sdk import GameAssetError

from .oxenfree_assets import OxenfreeTextureWriter, UNITY
from .texture import RawTextureCodec, describe


PACKAGE = 'vn_unity_container:love-money-loose-textures'
IMAGE = 'vn_unity_container:love-money-loose-raw'
ASSET = "Love, Money, Rock'n'Roll_Data/resources.assets"
RESOURCE = ASSET + '.resS'
STREAM_DESCRIPTOR_TAIL = bytes(16)


class LoveMoneyLoosePackage(OxenfreeTextureWriter):
    codec_id = PACKAGE

    @staticmethod
    def validate_config(config):
        OxenfreeTextureWriter.validate_config(config)
        if (config['unity_version'] != UNITY or config['asset_file'] != ASSET
                or tuple(config['resource_files']) != (RESOURCE,) or config.get('resource_aliases')):
            raise GameAssetError('config', 'Select the exact Love, Money loose resources pair')

    def inline_tail(self, source, offset, count):
        if count == len(STREAM_DESCRIPTOR_TAIL):
            tail = self.serialized.read(source, offset, count)
            return tail if tail == STREAM_DESCRIPTOR_TAIL else None
        return super().inline_tail(source, offset, count)


class LoveMoneyLooseRaw(RawTextureCodec):
    codec_id = IMAGE

    def split(self, raw, config):
        if type(raw) is not bytes:
            raise GameAssetError('variant', 'Loose native texture must be an immutable snapshot')
        native = describe(raw[:73728], config['unity_version'], len(raw))
        split_at = native.pixel_offset + native.byte_count
        if raw[split_at:] == STREAM_DESCRIPTOR_TAIL:
            return raw[:split_at], STREAM_DESCRIPTOR_TAIL
        return raw, b''

    def decode(self, raw, config):
        self.validate_config(config)
        body, tail = self.split(raw, config)
        base = super().decode(body, config)
        return replace(base, raw=raw) if tail else base

    def encode(self, document, replacements, config):
        self.validate_config(config)
        body, tail = self.split(document.raw, config)
        return super().encode(replace(document, raw=body), replacements, config) + tail
