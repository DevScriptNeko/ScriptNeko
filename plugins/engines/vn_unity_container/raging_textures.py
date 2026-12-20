# SPDX-License-Identifier: GPL-3.0-only
"""Exact Unity 2018.3.10f1 streamed raw and palette-preserving textures."""

from .coffee2_stream_package import SelectedTextTexturePackage
from .naninovel_texture import NaninovelBlockTexture, NaninovelTextureLayout


UNITY = '2018.3.10f1'


class RagingLoopTextureLayout(NaninovelTextureLayout):
    unity_version = UNITY


class RagingLoopTexturePackage(RagingLoopTextureLayout, SelectedTextTexturePackage):
    codec_id = 'vn_unity_container:raging-loop-native-package'
    unity_versions = (UNITY,)
    offset_format = 'I'
    max_source = 64 * 1024**2
    max_group = 128 * 1024**2
    max_text = 4 * 1024**2


class RagingLoopRaw(RagingLoopTextureLayout, NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:raging-loop-texture-raw', 'raw'
    variant = 'raging-loop-unity2018-native-raw-v1'


class RagingLoopBc1(RagingLoopTextureLayout, NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:raging-loop-texture-bc1', 'bc1'
    variant = 'raging-loop-unity2018-native-bc1-palette-v1'


class RagingLoopBc3(RagingLoopTextureLayout, NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:raging-loop-texture-bc3', 'bc3'
    variant = 'raging-loop-unity2018-native-bc3-palette-v1'
