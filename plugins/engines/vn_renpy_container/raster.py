"""Standard PNG/JPEG/WebP through the public SDK, independent of scripts."""
from collections.abc import Mapping

from scriptneko.sdk import GameAssetError, RasterImageCodec


class RenpyRasterCodec:
    api_version = 1
    codec_id = 'vn_renpy_container:raster'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self._raster = RasterImageCodec(self.codec_id, version=self.version)

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'format'}
                or type(config['format']) is not str or config['format'] not in ('png', 'jpeg', 'webp')):
            raise GameAssetError('config', 'RenPy raster requires an explicit standard PNG, JPEG or WebP format')
        self._raster.validate_config(config)

    def decode(self, raw, config):
        self.validate_config(config)
        return self._raster.decode(raw, config)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        return self._raster.encode(document, replacements, config)
