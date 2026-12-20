# SPDX-License-Identifier: GPL-3.0-only
"""Reuse the exact If Found native package and require a Polish target in this recipe."""

from scriptneko.sdk import GameAssetError

from .iffound_rgb_cube import IfFoundRgbCubemapPackage


class IfFoundPolishLabelPackage(IfFoundRgbCubemapPackage):
    codec_id = 'vn_unity_container:iffound-polish-label-package'

    def validate_context(self, config, *, context):
        super().validate_context(config, context=context)
        if context.target_locale != 'pl':
            raise GameAssetError('context', 'The If Found speaker-label recipe requires Polish as the target language')
