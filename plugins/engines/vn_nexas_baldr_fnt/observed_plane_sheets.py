# SPDX-License-Identifier: GPL-3.0-only
"""Opacity sheets for Baldr font planes with a stock-authenticated color relationship."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import GameAssetError

from . import font_opacity_sheets as base
from .plugin import HEAD, METRIC


CODEC = 'vn_nexas_baldr_fnt:verified-local-plane-opacity-sheets'
VARIANT = 'baldr-sky-stock-font-observed-pairs-v1'
MODE = 'observed_interleaved_planes'
TRANSLATE_INK = bytes(1 if value else 0 for value in range(256))


def glyph_layout(raw):
    if type(raw) is not bytes or len(raw)<HEAD.size:
        raise GameAssetError('layout', 'Expected bounded native font bytes')
    magic,version,count = HEAD.unpack_from(raw)
    if magic==b'FNTu' and version==1:
        normalized = b'FNTv'+raw[4:]
        return base.glyph_layout(normalized)
    return base.glyph_layout(raw)


def signature(raw,active):
    protected = bytearray(raw)
    for _,width,height,start in active:
        end = start+2*width*height
        opacity = raw[start+1:end:2]
        protected[start+1:end:2] = opacity.translate(TRANSLATE_INK)
    return sha256(protected).hexdigest()


def witness(raw):
    active = glyph_layout(raw)
    by_color = [0]*256
    for _,width,height,start in active:
        stop = start+2*width*height
        for color,alpha in zip(raw[start:stop:2],raw[start+1:stop:2],strict=True):
            by_color[color] |= 1<<alpha
    union = 0
    for observed in by_color:
        union |= observed
    return dict(mode=MODE,size=len(raw),structure_sha256=signature(raw,active),observed_alpha_bits=by_color,
                levels=frozenset(alpha for alpha in range(256) if union&(1<<alpha))|{0})


class ObservedPlaneSheets(base.FontOpacitySheets):
    codec_id = CODEC

    def _layout(self, raw, config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','font'} or config['variant']!=VARIANT
                or type(config['font']) is not str):
            raise GameAssetError('config', 'Select a verified native font plane')
        bank = self.banks.get(config['font'])
        if bank is None or type(raw) is not bytes or len(raw)!=bank['size']:
            raise GameAssetError('edition', 'Font differs from the verified native source')
        active = glyph_layout(raw)
        if signature(raw,active)!=bank['structure_sha256']:
            raise GameAssetError('nonrepresentable', 'Keep original font metrics, color plane, and ink extents')
        allowed = bank['observed_alpha_bits']
        for _,width,height,start in active:
            stop = start+2*width*height
            if any(not (allowed[color]&(1<<alpha))
                   for color,alpha in zip(raw[start:stop:2],raw[start+1:stop:2],strict=True)):
                raise GameAssetError('nonrepresentable', 'Use opacity values paired with the original color')
        return base.pages(active),bank
