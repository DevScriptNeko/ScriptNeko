# SPDX-License-Identifier: GPL-3.0-only
"""Extend the existing exact opaque BC1 writer to the pinned later Unity carrier."""

from hashlib import sha256

from .opaque import ExactBlackBC1, fail


ID = 'vn_higurashi5_exact_opaque:black-bc1-late'
CONFIG = {'variant': 'stock-56-20172-v17-textures-v1', 'unity_version': '5.6.7f1'}
HEADER = '153593f5bafb664a8ab73207c28e2760ca966cab872443f47c9cd1bc6ad254a0'


class ExactLateBlackBC1(ExactBlackBC1):
    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.codec_id = ID

    def validated_config(self, config):
        if dict(config) != CONFIG:
            fail('config', 'Select the exact Chapter 7 Unity 5.6.7f1 texture layout')
        return config

    @staticmethod
    def describe_texture(prefix, version, size):
        from plugins.vn_higurashi78_unity.native import describe

        layout = describe(prefix, version, size)
        traits = (layout.name, layout.width, layout.height, layout.native_format, layout.mip_count, layout.byte_count)
        if traits != ('black', 800, 600, 10, 1, 240000) or sha256(layout.prefix).hexdigest() != HEADER:
            fail('geometry', 'The reserved Chapter 7 black BC1 texture header differs')
        return layout
