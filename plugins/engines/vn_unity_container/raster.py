"""Public SDK PNG/JPEG delegation, limited to loose native raster files."""
from collections.abc import Mapping

from scriptneko.sdk import GameAssetError, RasterImageCodec


class LooseRasterCodec:
    api_version = 1
    codec_id = 'vn_unity_container:raster'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self._raster = RasterImageCodec(self.codec_id, version=self.version)

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'format'}
                or config['format'] not in ('png', 'jpeg')):
            raise GameAssetError('config', 'Loose Unity media requires explicit png or jpeg format')
        self._raster.validate_config(config)

    def decode(self, raw, config):
        self.validate_config(config)
        return self._raster.decode(raw, config)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        return self._raster.encode(document, replacements, config)
