# SPDX-License-Identifier: GPL-3.0-only
"""Editable packed opacity sheets for Baldr Sky banks with verified pixel planes."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .plugin import HEAD, METRIC


CODEC = 'vn_nexas_baldr_fnt:verified-opacity-sheets'
VARIANT = 'baldr-sky-stock-font-opacity-sheets-v1'
PAGE = 512
WHITE = bytes([255])
BINARY_PLANE = bytes(255 if value else 0 for value in range(256))


def pages(active):
    sheets, group = [],[]
    x = y = row_height = 0
    for ordinal,width,height,start in active:
        if x+width>PAGE:
            x = 0
            y += row_height+1
            row_height = 0
        if y+height>PAGE:
            sheets.append(group)
            group = []
            x = y = row_height = 0
        group.append((ordinal,width,height,start,x,y))
        x += width+1
        row_height = max(row_height,height)
    if group:
        sheets.append(group)
    return sheets


def structure(raw, layout, mode, levels):
    native = bytearray(raw)
    for _,width,height,start in layout:
        pixels = width*height
        stop = start+2*pixels
        color,mask = raw[start:stop:2],raw[start+1:stop:2]
        if set(mask)-levels:
            raise GameAssetError('variant', 'Native opacity values fall outside the reviewed palette')
        expected = mask.translate(BINARY_PLANE) if mode=='binary_first_plane' else WHITE*pixels
        if color!=expected:
            raise GameAssetError('variant', 'Native first and second planes disagree with their verified relationship')
        if mode=='binary_first_plane':
            native[start:stop:2] = bytes(pixels)
        native[start+1:stop:2] = bytes(pixels)
    return sha256(native).hexdigest()


def glyph_layout(raw):
    if type(raw) is not bytes or len(raw)<HEAD.size:
        raise GameAssetError('layout', 'Expected bounded native font bytes')
    magic,version,count = HEAD.unpack_from(raw)
    stop = HEAD.size+count*METRIC.size
    if magic not in {b'FNT\0',b'FNTv'} or version!=1 or not 0<count<=100000 or stop>len(raw):
        raise GameAssetError('layout', 'Native font header is outside the verified geometry')
    active = [(i,width,height,start) for i,(_,width,height,start) in enumerate(
        METRIC.iter_unpack(raw[HEAD.size:stop])) if start]
    if not active or active[0][3]<stop:
        raise GameAssetError('layout', 'Native glyphs overlap the metric table')
    ends = [row[3] for row in active[1:]]+[len(raw)]
    if any(not (0<width<=256 and 0<height<=256 and start+2*width*height==end)
           for (_,width,height,start),end in zip(active,ends,strict=True)):
        raise GameAssetError('layout', 'Native glyph pixel extents do not close exactly')
    return active


class FontOpacitySheets:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC
    can_write = True
    parallel_decode = True

    def __init__(self, banks):
        self.banks = banks

    def _layout(self, raw, config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','font'} or config['variant']!=VARIANT
                or type(config['font']) is not str):
            raise GameAssetError('config', 'Select a verified Baldr Sky opacity bank')
        bank = self.banks.get(config['font'])
        if bank is None or type(raw) is not bytes or len(raw)!=bank['size']:
            raise GameAssetError('edition', 'Font differs from the verified native source')
        active = glyph_layout(raw)
        if structure(raw,active,bank['mode'],bank['levels'])!=bank['structure_sha256']:
            raise GameAssetError('edition', 'Native metrics or non-editable bytes changed')
        return pages(active), bank

    def decode(self, raw, config):
        sheets,_ = self._layout(raw,config)
        frames = []
        for i,group in enumerate(sheets):
            width = max(x+w for _,w,_,_,x,_ in group)
            height = max(y+h for _,_,h,_,_,y in group)
            alpha = bytearray(width*height)
            for _,w,h,start,x,y in group:
                for dy in range(h):
                    source = start+(dy*w)*2+1
                    dest = (y+dy)*width+x
                    alpha[dest:dest+w] = raw[source:source+2*w:2]
            rgba = bytearray(WHITE*(4*len(alpha)))
            rgba[3::4] = alpha
            frames.append(ImageFrame(f'glyph-page-{i+1:03d}',encode_rgba_png(width,height,bytes(rgba)),width,height))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self, document, replacements, config):
        if (type(document) is not ImageDocument or document.codec_id!=self.codec_id
                or not isinstance(replacements,Mapping) or self.decode(document.raw,config)!=document):
            raise GameAssetError('contract', 'Expected the original opacity-sheet snapshot')
        reference = {frame.frame_id:frame for frame in document.frames}
        if set(replacements)-reference.keys():
            raise GameAssetError('contract', 'Replacement references an unknown opacity page')
        sheets,bank = self._layout(document.raw,config)
        raw = bytearray(document.raw)
        expected = {}
        for i,group in enumerate(sheets):
            key = f'glyph-page-{i+1:03d}'
            if key not in replacements:
                continue
            width,height,pixels = decode_png_rgba(replacements[key])
            frame = reference[key]
            white = WHITE*(width*height)
            if ((width,height)!=(frame.width,frame.height) or
                    any(pixels[channel::4]!=white for channel in range(3))):
                raise GameAssetError('nonrepresentable', 'Opacity edits must keep white RGB and the original sheet dimensions')
            alpha = pixels[3::4]
            if set(alpha)-bank['levels']:
                raise GameAssetError('nonrepresentable', 'Use only native opacity levels for this font')
            for _,w,h,start,x,y in group:
                for dy in range(h):
                    pos = (y+dy)*width+x
                    line = alpha[pos:pos+w]
                    target = start+(dy*w)*2
                    raw[target+1:target+2*w:2] = line
                    if bank['mode']=='binary_first_plane':
                        raw[target:target+2*w:2] = line.translate(BINARY_PLANE)
            expected[key] = (width,height,pixels)
        native = bytes(raw)
        for frame in self.decode(native,config).frames:
            if frame.frame_id in expected and decode_png_rgba(frame.png)!=expected[frame.frame_id]:
                raise GameAssetError('nonrepresentable', 'Opacity edits cannot paint outside original glyphs')
        return native
