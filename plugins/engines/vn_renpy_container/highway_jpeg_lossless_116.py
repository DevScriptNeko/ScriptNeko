# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in image route for the verified Highway Blossoms Ren'Py 8.1.3 loader."""

from collections.abc import Mapping

from scriptneko.sdk import GameAssetError

from plugins.vn_renpy_container.jpeg_png import RenpyJpegPng


class HighwayJpegLossless(RenpyJpegPng):
    codec_id = 'vn_renpy_container:highway-813-jpeg-lossless'
    variant = 'highway-blossoms-451760-renpy-8.1.3-pygame-sdl2-jpeg-png-v1'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': HighwayJpegLossless.variant}:
            raise GameAssetError('config', 'Select the exact Highway Blossoms 8.1.3 JPEG/PNG loader')
