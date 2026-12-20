# SPDX-License-Identifier: GPL-3.0-only
"""Register the qualified plain Liar-soft archive, script and raster codecs."""
from .psd_layers import StockPsdLayers
from .gsc import LiarGsc
from .gahkthun_wait_speakers import ExactWaitSpeakerGsc
from .gahkthun_nameplate_speakers import ExactNameplateSpeakerGsc
from .lwg import LiarLwg
from .psd_first_layer_codec import GahkthunPsdFirstLayer
from .transition_mask import GahkthunTransitionMask
from .wcg import LiarWcg
from .wcg_4096 import LiarWcg4096
from .xfl import LiarXfl
from .compact_codecs import GahkthunCompactXfl, GahkthunCompactLwg


def setup(context):
    context.register_image_codec(StockPsdLayers())
    context.register_archive_codec(LiarXfl())
    context.register_format(LiarGsc())
    context.register_format(ExactWaitSpeakerGsc())
    context.register_format(ExactNameplateSpeakerGsc())
    context.register_image_codec(LiarWcg())
    context.register_image_codec(LiarWcg4096())
    context.register_image_codec(LiarLwg())
    context.register_image_codec(GahkthunTransitionMask())
    context.register_image_codec(GahkthunPsdFirstLayer())
    context.register_archive_codec(GahkthunCompactXfl())
    context.register_image_codec(GahkthunCompactLwg())
