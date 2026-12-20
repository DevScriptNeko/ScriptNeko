# SPDX-License-Identifier: GPL-3.0-only
"""Nightshade headerless source font with stable ordinal coverage pages."""
from collections.abc import Mapping
from math import ceil

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

CODEC='vn_circus_crx:nightshade-bitmap-font'
VARIANT='nightshade-font0-img-34px-low-nibble-v1'
SIDE=34
CELL_BYTES=SIDE*SIDE//2
COUNT=94*94
COLS=16
ROWS=8
COLUMNS_PX=COLS*SIDE
ROWS_PX=ROWS*SIDE
SLOTS=COLS*ROWS
PALETTE=(0,9,11,13,15)
WIRE=tuple(high*16+low for high in PALETTE for low in PALETTE)
FORWARD=tuple(bytes((255,255,255,(b&15)*17,255,255,255,(b>>4)*17)) for b in range(256))
ALPHA={value*17:value for value in PALETTE}
PAGES=ceil(COUNT/SLOTS)
HEADER_ROWS=4
FOOTER_ROWS=4


def pad_error():
    return GameAssetError('geometry','Nightshade font cell blank margins must remain transparent')


def validate(raw, check):
    if type(raw) is not bytes or len(raw)!=COUNT*CELL_BYTES:
        raise GameAssetError('layout','Nightshade font requires exactly 8,836 native cells')
    if raw.translate(None,bytes(WIRE)):
        raise GameAssetError('palette','Nightshade font contains unsupported alpha levels')
    row=SIDE//2
    for offset in range(0,len(raw),CELL_BYTES):
        if offset% (CELL_BYTES*SLOTS)==0:
            check()
        cell=raw[offset:offset+CELL_BYTES]
        if any(cell[:row*HEADER_ROWS]) or any(cell[-row*FOOTER_ROWS:]):
            raise pad_error()


def image_for(raw, page, check):
    width,height=COLUMNS_PX,ROWS_PX
    output=bytearray(b'\xff\xff\xff\0'*(width*height))
    first=page*SLOTS
    native_row=SIDE//2
    for slot in range(first,min(first+SLOTS,COUNT)):
        local=slot-first
        x=local%COLS*SIDE
        y=local//COLS*SIDE
        for row in range(HEADER_ROWS,SIDE-FOOTER_ROWS):
            pos=slot*CELL_BYTES+row*native_row
            line=b''.join(FORWARD[b] for b in raw[pos:pos+native_row])
            center=((y+row)*width+x)*4
            output[center:center+len(line)]=line
        if slot%16==0:
            check()
    return bytes(output)


def replace_page(canvas, page, output, check):
    first=page*SLOTS
    width=COLUMNS_PX
    for local in range(SLOTS):
        slot=first+local
        start=slot*CELL_BYTES
        x=local%COLS*SIDE
        y=local//COLS*SIDE
        for row in range(SIDE):
            begin=((y+row)*width+x)*4
            rgba=canvas[begin:begin+SIDE*4]
            alpha=rgba[3::4]
            if slot>=COUNT or row<HEADER_ROWS or row>=SIDE-FOOTER_ROWS:
                if any(alpha):
                    raise pad_error()
                continue
            if any(channel!=255 for color in range(3) for channel in rgba[color::4]):
                raise GameAssetError('palette','Nightshade font pages contain only white glyph alpha')
            try:
                encoded=bytes(ALPHA[a] | ALPHA[b]<<4 for a,b in zip(alpha[::2],alpha[1::2],strict=True))
            except KeyError as error:
                raise GameAssetError('palette','Use native alpha levels 0, 153, 187, 221, or 255') from error
            at=start+row*(SIDE//2)
            output[at:at+len(encoded)]=encoded
        if slot%16==0:
            check()


class NightshadeBitmapFont:
    api_version=1
    version='1.0.0'
    codec_id=CODEC
    can_write=True

    def __init__(self, check=lambda:None):
        self.check=check

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact Nightshade source bitmap font')

    def decode(self, raw, config):
        self.validate_config(config)
        validate(raw,self.check)
        frames=[]
        for page in range(PAGES):
            pixels=image_for(raw,page,self.check)
            png=encode_rgba_png(COLUMNS_PX,ROWS_PX,pixels)
            frames.append(ImageFrame(f'glyph-page-{page+1:03d}',png,COLUMNS_PX,ROWS_PX))
        return ImageDocument(CODEC,raw,tuple(frames))

    def encode(self, doc, replacements, config):
        self.validate_config(config)
        if (type(doc) is not ImageDocument or doc.codec_id!=CODEC
                or not isinstance(replacements,Mapping)):
            raise GameAssetError('snapshot','Use the original immutable Nightshade font image')
        original=self.decode(doc.raw,config)
        frames={f.frame_id:f for f in original.frames}
        if doc!=original or set(replacements)-frames.keys():
            raise GameAssetError('snapshot','Nightshade font page identity changed')
        if not replacements:
            return original.raw
        output=bytearray(original.raw)
        for key,target in replacements.items():
            self.check()
            page=int(key[-3:])-1
            width,height,pixels=decode_png_rgba(target)
            if (width,height)!=(COLUMNS_PX,ROWS_PX):
                raise GameAssetError('geometry','Nightshade font page dimensions are fixed')
            if pixels!=image_for(original.raw,page,self.check):
                replace_page(pixels,page,output,self.check)
            if image_for(output,page,self.check)!=pixels:
                raise GameAssetError('verify','Nightshade glyph data does not reproduce the replacement pixels')
        updated=bytes(output)
        validate(updated,self.check)
        return updated
