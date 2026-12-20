# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in English package including the third map and UI scope."""

from .expanded_package import TrailsExpandedStoryPackage
from .world_ui import TrailsWorldUiFormat


class TrailsWorldStoryPackage(TrailsExpandedStoryPackage):
    codec_id = 'vn_falcom_trails:sky-first-english-story-world-ui'
    variant = 'trails-sky-en-world-ui-v1'
    ui_adapter = TrailsWorldUiFormat
