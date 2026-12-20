# SPDX-License-Identifier: GPL-3.0-only
"""Representable PNG tile edit of full and cropped NG BC7 image planes."""
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from . import bc7


ID='vn_spirit_hunter_ng_bra:exgr-bc7'
VARIANT='spirit-hunter-ng-exgr-bc7-exact-v1'
HEADER=Struct('<II12H')


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    digest: bytes

    def tiles(self):
        length=1024
        for y in range(0,self.height,length):
            for x in range(0,self.width,length):
                yield (f'tile-{x//length:02}-{y//length:02}',
                       (x,y,min(x+length,self.width),min(y+length,self.height)))


def family(header):
    size,pitch,w,h,x,y,w2,h2,x2,y2,flags,a,b,c=HEADER.unpack(header)
    if (not 1<=w<=4096 or not 1<=h<=4096 or not 1<=w2<=4096 or not 1<=h2<=4096
            or flags not in (0,1) or a or b or c):
        raise GameAssetError('variant','Unsupported NG native EXGr header')
    if size==16*((w+3)//4)*((h+3)//4):
        return 'bc7',w,h
    if size==16*((w2+3)//4)*((h2+3)//4):
        return 'bc7',w2,h2
    if size==4*w*h and w==w2 and h==h2 and pitch==w*4:
        # The exact three known native 32-bit fields remain opaque until their
        # channel layout has an independent proof.
        return 'unqualified-raw',w,h
    raise GameAssetError('variant','NG EXGr plane is outside the proven block layouts')


def layout(raw):
    if type(raw) is not bytes or len(raw)<HEADER.size+16:
        raise GameAssetError('bounds','NG EXGr BC7 descriptor or payload is absent')
    desc=raw[:HEADER.size]
    mode,w,h=family(desc)
    if mode!='bc7' or len(raw)!=HEADER.size+16*((w+3)//4)*((h+3)//4) or not all(raw[HEADER.size::16]):
        raise GameAssetError('variant','NG EXGr payload is not a complete admitted BC7 surface')
    return Layout(w,h,sha256(raw).digest())


class NgBc7:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact NG native EXGr BC7 variant')

    def decode(self,raw,config):
        self.validate_config(config)
        native=layout(raw)
        width,height=native.width,native.height
        image=Image.frombytes('RGBA',(width,height),bc7.decode(raw[HEADER.size:],width,height))
        frames=[]
        for key,box in native.tiles():
            tile=image.crop(box)
            frames.append(ImageFrame(key,encode_rgba_png(tile.width,tile.height,tile.tobytes()),tile.width,tile.height))
        return ImageDocument(ID,raw,tuple(frames),native)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        raw=document.raw
        native=layout(raw)
        if document.codec_id!=ID or document.state!=native:
            raise GameAssetError('snapshot','NG BC7 native image changed')
        if not replacements:
            return raw
        tiles=dict(native.tiles())
        if set(replacements)-tiles.keys():
            raise GameAssetError('key','NG BC7 edit specified an unknown native tile')
        rebuilt=bytearray(raw)
        stride=((native.width+3)//4)*16
        for key,png in replacements.items():
            x,y,right,bottom=tiles[key]
            w,h,rgba=decode_png_rgba(png)
            if (w,h)!=(right-x,bottom-y):
                raise GameAssetError('geometry','NG BC7 replacement changed native tile dimensions')
            row_size=((w+3)//4)*16
            starts=tuple(HEADER.size+(y//4+row)*stride+x//4*16 for row in range((h+3)//4))
            originals=b''.join(raw[offset:offset+row_size] for offset in starts)
            patched=bc7.encode(originals,w,h,rgba,lambda:None)
            for index,offset in enumerate(starts):
                rebuilt[offset:offset+row_size]=patched[index*row_size:(index+1)*row_size]
        return bytes(rebuilt)
