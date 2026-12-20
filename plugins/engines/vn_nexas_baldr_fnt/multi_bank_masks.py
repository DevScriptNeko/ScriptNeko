# SPDX-License-Identifier: GPL-3.0-only
"""Editable opacity only for verified glyphs in the exact local Baldr Sky fonts."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .plugin import HEAD, METRIC


CODEC = 'vn_nexas_baldr_fnt:verified-ascii-masks'
VARIANT = 'baldr-sky-source-verified-fnt-ascii-v1'


class VerifiedAsciiMasks:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC
    can_write = True
    parallel_decode = True

    def __init__(self, fonts):
        self.fonts = fonts

    def _layout(self, raw, config):
        if (not isinstance(config, Mapping) or set(config)!={'variant','font'} or config['variant']!=VARIANT
                or type(config['font']) is not str):
            raise GameAssetError('config', 'Select a verified Baldr Sky font')
        preset = self.fonts.get(config['font'])
        if preset is None or type(raw) is not bytes or len(raw)!=preset['byte_length']:
            raise GameAssetError('edition', 'Font differs from the verified native source')
        if raw[:HEAD.size].hex()!=preset['native_header']:
            raise GameAssetError('layout', 'Native font header differs from the verified layout')

        _, _, count = HEAD.unpack_from(raw)
        end = HEAD.size+count*METRIC.size
        rows = tuple(METRIC.iter_unpack(raw[HEAD.size:end]))
        spans = {}
        protected = bytearray(raw)
        for letter in preset['supported_mask_symbols']:
            _, width, height, start = rows[ord(letter)-32]
            stop = start+2*width*height
            if not (end<=start<stop<=len(raw)):
                raise GameAssetError('layout', 'Native glyph extends outside the font')
            spans[f'mask-{letter}'] = (width,height,start,stop)
            protected[start+1:stop:2] = bytes(width*height)
        if sha256(protected).hexdigest()!=preset['immutable_normalized_sha256']:
            raise GameAssetError('edition', 'Font metrics or non-editable bytes differ from the verified source')
        return spans

    def decode(self, raw, config):
        frames = []
        for key,(width,height,start,stop) in self._layout(raw,config).items():
            native_plane = raw[start:stop:2]
            rgba = bytearray(4*width*height)
            for channel in range(3):
                rgba[channel::4] = native_plane
            rgba[3::4] = raw[start+1:stop:2]
            frames.append(ImageFrame(key,encode_rgba_png(width,height,bytes(rgba)),width,height))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id or not isinstance(replacements,Mapping):
            raise GameAssetError('contract', 'Expected a captured native Baldr Sky font')
        spans = self._layout(document.raw,config)
        if set(replacements)-spans.keys() or self.decode(document.raw,config)!=document:
            raise GameAssetError('contract', 'Font frames differ from the verified snapshot')
        raw = document.raw
        output = bytearray(raw)
        for key,png in replacements.items():
            width,height,start,stop = spans[key]
            new_width,new_height,rgba = decode_png_rgba(png)
            plane,alpha = raw[start:stop:2],raw[start+1:stop:2]
            if (new_width,new_height)!=(width,height) or any(rgba[channel::4]!=plane for channel in range(3)):
                raise GameAssetError('nonrepresentable', 'Glyph geometry and the native first plane must be preserved')
            if any(color!=255 and old!=new for color,old,new in zip(plane,alpha,rgba[3::4],strict=True)):
                raise GameAssetError('nonrepresentable', 'Only white mask pixels can change opacity')
            output[start+1:stop:2] = rgba[3::4]
        native = bytes(output)
        self._layout(native,config)
        return native
