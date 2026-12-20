# SPDX-License-Identifier: GPL-3.0-only
"""Register the independently qualified WillV2 image codecs."""
from collections.abc import Mapping

from scriptneko.sdk import GameAssetError, RasterImageCodec
from .archive import WillV2ArchiveCodec, WillV2PnapArchiveCodec
from .pnap import PnapImageCodec


class PNGCodec(RasterImageCodec):
    def __init__(self):
        super().__init__("vn_advhd_plain:raster", version="1.0.0")

    def _selected(self, config):
        if not isinstance(config, Mapping):
            raise GameAssetError("config", "Select the explicit PNG raster format")
        pairs = tuple(config.items())
        if (len(pairs) != 1 or type(pairs[0]) is not tuple or len(pairs[0]) != 2
                or any(type(v) is not str for v in pairs[0]) or pairs[0] != ("format", "png")):
            raise GameAssetError("config", "Select the explicit PNG raster format")
        return "png"

    def encode(self, document, replacements, config):
        self._selected(config)
        if not isinstance(replacements, Mapping):
            raise GameAssetError("contract", "PNG replacements require an immutable byte mapping")
        frozen = {}
        for pair in replacements.items():
            if (len(frozen) >= 4096 or type(pair) is not tuple or len(pair) != 2
                    or type(pair[0]) is not str or type(pair[1]) is not bytes or pair[0] in frozen):
                raise GameAssetError("contract", "PNG replacement entries must be unique frame IDs and bytes")
            frozen[pair[0]] = pair[1]
        return super().encode(document, frozen, {"format": "png"})


def setup(context):
    context.register_archive_codec(WillV2ArchiveCodec())
    context.register_image_codec(PNGCodec())
    context.register_archive_codec(WillV2PnapArchiveCodec())
    context.register_image_codec(PnapImageCodec())
    from .wings import WingsArchive
    context.register_archive_codec(WingsArchive())
