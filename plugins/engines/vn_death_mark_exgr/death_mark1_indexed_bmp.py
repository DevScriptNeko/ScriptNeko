# SPDX-License-Identifier: GPL-3.0-only
"""Exact index-plane views for unprotected EXGr top-down BMP planes."""
from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


ID = 'vn_death_mark_exgr:indexed8-topdown-bmp'
VARIANT = 'death-mark-sidecar-bmp-indexed8-v1'
PIXELS = 1078


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    stride: int
    digest: bytes


def layout(raw):
    if type(raw) is not bytes or not 1078 < len(raw) <= 5*1024**2 or not raw.startswith(b'BM'):
        raise GameAssetError('variant', 'Expected a bounded Death Mark indexed bitmap')
    size,a,b,pixel_start,dib,w,h,planes,depth,compression,data_size=unpack_from('<IHHIIiiHHII',raw,2)
    stride=(w+3)&~3
    if ((size,a,b,pixel_start,dib,planes,depth,compression,data_size)!=(len(raw),0,0,PIXELS,40,1,8,0,len(raw)-PIXELS)
            or not 1<=w<=2048 or not 1<=-h<=2048 or len(raw)!=PIXELS+stride*-h):
        raise GameAssetError('variant', 'Unsupported Death Mark indexed bitmap header')
    if unpack_from('<II',raw,46)!=(256,0):
        raise GameAssetError('variant','Expected the exact 256-entry Death Mark bitmap palette')
    return Layout(w,-h,stride,sha256(raw).digest())


class DeathMarkIndexedBitmap:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select only the exact Death Mark top-down bitmap')

    def decode(self,raw,config):
        self.validate_config(config)
        native=layout(raw)
        source=raw[PIXELS:]
        if native.stride==native.width:
            indexes=source
        else:
            indexes=b''.join(source[i:i+native.width] for i in range(0,len(source),native.stride))
        # Gray values encode index numbers, independently of BMP palette semantics.
        rgba=bytearray(len(indexes)*4)
        rgba[0::4]=rgba[1::4]=rgba[2::4]=indexes
        rgba[3::4]=b'\xff'*len(indexes)
        frame=ImageFrame('palette-indexes',encode_rgba_png(native.width,native.height,bytes(rgba)),native.width,native.height)
        return ImageDocument(ID,raw,(frame,),native)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        native=layout(document.raw)
        if document.codec_id!=ID or document.state!=native:
            raise GameAssetError('snapshot','Death Mark indexed bitmap identity changed')
        if not replacements:
            return document.raw
        if set(replacements)!={'palette-indexes'}:
            raise GameAssetError('key','Death Mark indexed bitmap exposes one editable index plane')
        w,h,rgba=decode_png_rgba(replacements['palette-indexes'])
        if (w,h)!=(native.width,native.height):
            raise GameAssetError('image','Death Mark indexed bitmap dimensions must match')
        indexes=rgba[0::4]
        if rgba[1::4]!=indexes or rgba[2::4]!=indexes or rgba[3::4]!=b'\xff'*(w*h):
            raise GameAssetError('palette','Death Mark index edits require opaque gray values between 0 and 255')
        data=bytearray(document.raw)
        for y in range(h):
            row=PIXELS+y*native.stride
            data[row:row+w]=indexes[y*w:(y+1)*w]
        return bytes(data)
