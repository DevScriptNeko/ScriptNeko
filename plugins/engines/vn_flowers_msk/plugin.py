# SPDX-License-Identifier: GPL-3.0-only
"""Register only the staged FLOWERS winter region-map image codec."""
from .codec import FlowersSearchRegionMap


def setup(context):
    context.register_image_codec(FlowersSearchRegionMap())
