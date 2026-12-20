"""Explicit standard PNG view through the public ScriptNeko raster SDK."""
from collections.abc import Mapping

from scriptneko.sdk import GameAssetError, RasterImageCodec


class MagesPngCodec:
    api_version = 1
    codec_id = 'vn_mages_container:png'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self._native = RasterImageCodec(self.codec_id, version=self.version)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'format': 'png'}:
            raise GameAssetError('config', 'MAGES PNG requires the explicit standard PNG format')
        self._native.validate_config(config)

    def decode(self, raw, config):
        self.validate_config(config)
        return self._native.decode(raw, config)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        return self._native.encode(document, replacements, config)
