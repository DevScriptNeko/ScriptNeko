# SPDX-License-Identifier: GPL-3.0-only
"""Exact native EXGr BGRA plane with bounded PNG tile views."""
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


ID='vn_death_mark_exgr:bgra32'
VARIANT='death-mark-exgr-straight-bgra-v1'
HEADER=Struct('<II12H')
TILE=1024


@dataclass(frozen=True)
class Plane:
    width: int
    height: int
    snapshot: bytes

    def tiles(self):
        for top in range(0,self.height,TILE):
            for left in range(0,self.width,TILE):
                yield f'tile-{left//TILE:02}-{top//TILE:02}',(left,top,min(self.width,left+TILE),min(self.height,top+TILE))


def dimensions(raw):
    if type(raw) is not bytes or len(raw)<HEADER.size+4:
        raise GameAssetError('bounds','EXGr BGRA plane lacks its 32-byte native descriptor')
    size,stride,w,h,_,_,w2,h2,_,_,variant,param,r1,r2=HEADER.unpack_from(raw)
    if (not 1<=w<=4096 or not 1<=h<=4096 or (w,h)!=(w2,h2) or size!=len(raw)-HEADER.size
            or stride!=w*4 or size!=stride*h or variant not in (0,1) or param or r1 or r2):
        raise GameAssetError('variant','Unsupported exact EXGr BGRA descriptor')
    return w,h


class DeathMarkBgra:
    api_version=1
    can_write=True
    codec_id=ID
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact Death Mark EXGr native BGRA plane')

    def decode(self,raw,config):
        self.validate_config(config)
        native=Plane(*dimensions(raw),sha256(raw).digest())
        image=Image.frombytes('RGBA',(native.width,native.height),raw[HEADER.size:],'raw','BGRA')
        frames=[]
        for key,box in native.tiles():
            tile=image.crop(box)
            w,h=tile.size
            frames.append(ImageFrame(key,encode_rgba_png(w,h,tile.tobytes()),w,h))
        return ImageDocument(ID,raw,tuple(frames),native)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        raw=document.raw
        native=Plane(*dimensions(raw),sha256(raw).digest())
        if document.codec_id!=ID or document.state!=native:
            raise GameAssetError('snapshot','EXGr BGRA native image changed')
        tiles=dict(native.tiles())
        if not replacements:
            return raw
        if set(replacements)-tiles.keys():
            raise GameAssetError('key','EXGr BGRA replacement identifies an unknown native tile')
        changed=bytearray(raw)
        for key,png in replacements.items():
            x,y,right,bottom=tiles[key]
            w,h,rgba=decode_png_rgba(png)
            if (w,h)!=(right-x,bottom-y):
                raise GameAssetError('image','EXGr BGRA replacement tile changed geometry')
            block=Image.frombytes('RGBA',(w,h),rgba).tobytes('raw','BGRA')
            for row in range(h):
                offset=HEADER.size+((y+row)*native.width+x)*4
                changed[offset:offset+w*4]=block[row*w*4:(row+1)*w*4]
        return bytes(changed)
