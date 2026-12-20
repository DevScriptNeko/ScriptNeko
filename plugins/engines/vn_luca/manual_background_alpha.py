# SPDX-License-Identifier: GPL-3.0-only
"""Preserve the exact uniform manual fill while exposing its native alpha indices."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import GameAssetError,ImageDocument,decode_png_rgba
from .cz import CzImageCodec,TAG248_VARIANTS


CODEC = 'vn_luca:loopers-manual-background-alpha'
CONFIG = {'variant':'loopers-steam-manual-uniform-bg-indexed-alpha-v1'}
ORIGINAL_SHA256 = 'fe0fc94ef44043ebf68c731b66eb3dc78f15d42bc5d8fc79a1dab0b17bad6494'
NATIVE = {'variant':TAG248_VARIANTS[1]}
WIDTH, HEIGHT = 1920,1080


class LoopersManualBackgroundAlpha:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True

    def __init__(self,cancellation=None):
        self.cz = CzImageCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Select the exact Steam LOOPERS manual background')

    def decode(self,raw,config):
        self.validate_config(config)
        parsed = self.cz._parse(raw,NATIVE['variant'])
        if (parsed.width,parsed.height,parsed.depth_tag)!=(WIDTH,HEIGHT,248) or any(parsed.palette[index::4].strip(b'\0') for index in range(3)):
            raise GameAssetError('layout','Expected the native black tag-248 manual background')
        return ImageDocument(CODEC,raw,self.cz._frames(parsed))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=CODEC or not isinstance(replacements,Mapping):
            raise GameAssetError('contract','Expected the original manual background and a canvas image')
        if sha256(document.raw).hexdigest()!=ORIGINAL_SHA256 or document!=self.decode(document.raw,config):
            raise GameAssetError('snapshot','The exact inspected stock background is required')
        frame, = document.frames
        if set(replacements)-{frame.frame_id}:
            raise GameAssetError('frame','Only the manual background canvas is editable')
        if not replacements:
            return document.raw
        width,height,pixels = decode_png_rgba(replacements[frame.frame_id])
        if (width,height)!=(WIDTH,HEIGHT) or any(pixels[index::4].strip(b'\0') for index in range(3)):
            raise GameAssetError('representation','Use the native black fill and change only its transparency')
        parsed = self.cz._parse(document.raw,NATIVE['variant'])
        if pixels==parsed.rgba:
            return document.raw
        body_at = len(parsed.header)+1024
        if self.cz._expand(document.raw[body_at:],width*height).strip(b'\0'):
            raise GameAssetError('snapshot','The native background no longer uses only its stock fill index')
        alpha = pixels[3::4]
        new_values = sorted(set(alpha)-{255})
        palette = bytearray(parsed.palette)
        lookup = bytearray(256)
        for index,value in enumerate(new_values,1):
            palette[index*4+3] = value
            lookup[value] = index
        indices = alpha.translate(bytes(lookup))
        result = parsed.header+bytes(palette)+self.cz._pack_compact(indices,len(document.raw)+4*1024**2)
        if self.cz._parse(result,NATIVE['variant']).rgba!=pixels:
            raise GameAssetError('verification','Native manual background transparency did not reopen exactly')
        return result
