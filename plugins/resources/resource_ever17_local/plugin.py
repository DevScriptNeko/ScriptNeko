# SPDX-License-Identifier: GPL-3.0-only
"""Register the exact Ever17 English text and native WebP codecs."""
from collections.abc import Mapping
from scriptneko.sdk import GameAssetError, RasterImageCodec
from .english_mes import Ever17EnglishMes
from .expanded_english import Ever17ExpandedEnglishMes


class Ever17WebP(RasterImageCodec):
    @staticmethod
    def _config(config):
        if not isinstance(config, Mapping) or dict(config) != {"format": "webp"}:
            raise GameAssetError("config", "Ever17 WebP requires explicit WebP configuration")
        return "webp"


def setup(context):
    context.register_format(Ever17EnglishMes())
    context.register_format(Ever17ExpandedEnglishMes())
    context.register_image_codec(Ever17WebP('resource_ever17_local:webp'))
