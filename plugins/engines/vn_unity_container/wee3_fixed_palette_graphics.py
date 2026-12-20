# SPDX-License-Identifier: GPL-3.0-only
"""Exact palette projections for the unprotected local WEE3 HD Unity edition."""
from .wee_hd_graphics import WeeNativeBc1, WeeNativeBc3, WeeTextureStreams


UNITY = '2018.4.0f1'


class Wee3TextureStreams(WeeTextureStreams):
    codec_id = 'vn_unity_container:wee3-hd-texture-streams'
    unity_version = UNITY
    unity_versions = (UNITY,)
    allow_bc7 = False


class Wee3Bc1(WeeNativeBc1):
    codec_id = 'vn_unity_container:wee3-hd-texture-bc1'
    variant = 'wee3-hd-unity2018-bc1-palette-v1'
    unity_version = UNITY
    allow_bc7 = False


class Wee3Bc3(WeeNativeBc3):
    codec_id = 'vn_unity_container:wee3-hd-texture-bc3'
    variant = 'wee3-hd-unity2018-bc3-palette-v1'
    unity_version = UNITY
    allow_bc7 = False


BLOCK_CODECS = {10: Wee3Bc1, 12: Wee3Bc3}
