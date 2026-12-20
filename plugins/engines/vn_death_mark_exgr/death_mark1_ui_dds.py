# SPDX-License-Identifier: GPL-3.0-only
"""Native single-mip BGRA and DXT5 DDS tiles for Death Mark's UI archive."""
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct, unpack_from

from PIL import Image
from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame, decode_bc3_rgba,
                            decode_png_rgba, encode_bc3_palette_indices, encode_rgba_png)

from .death_mark1_bgra import Plane


ID='vn_death_mark_exgr:ui-dds'
VARIANT='death-mark-ui-dds-bgra-dxt5-one-mip-v1'
HEAD=128
PIXELS=Struct('<II4s5I')


@dataclass(frozen=True)
class State:
    plane: Plane
    mode: str


def describe(raw):
    if type(raw) is not bytes or len(raw)<=HEAD or not raw.startswith(b'DDS '):
        raise GameAssetError('variant','Expected a native Death Mark DDS image')
    length,flags,h,w,_,depth,mips=unpack_from('<7I',raw,4)
    if (length,flags,depth,mips)!=(124,4103,0,1) or not 1<=w<=4096 or not 1<=h<=4096:
        raise GameAssetError('variant','Unsupported Death Mark DDS geometry or mip count')
    pixels=PIXELS.unpack_from(raw,76)
    if pixels==(32,4,b'DXT5',0,0,0,0,0):
        mode='DXT5'
        size=((w+3)//4)*((h+3)//4)*16
    elif pixels==(32,65,b'\0'*4,32,0xff0000,0xff00,0xff,0xff000000):
        mode='BGRA'
        size=w*h*4
    else:
        raise GameAssetError('variant','Unsupported Death Mark DDS channels or compression')
    if len(raw)!=HEAD+size:
        raise GameAssetError('bounds','Death Mark DDS image size does not match its payload')
    return State(Plane(w,h,sha256(raw).digest()),mode)


class DeathMarkUiDds:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact Death Mark UI DDS variant')

    def decode(self,raw,config):
        self.validate_config(config)
        state=describe(raw)
        plane=state.plane
        size=plane.width,plane.height
        if state.mode=='BGRA':
            image=Image.frombytes('RGBA',size,raw[HEAD:],'raw','BGRA')
        else:
            image=Image.frombytes('RGBA',size,decode_bc3_rgba(raw[HEAD:],*size))
        frames=[]
        for key,rect in plane.tiles():
            view=image.crop(rect)
            frames.append(ImageFrame(key,encode_rgba_png(view.width,view.height,view.tobytes()),view.width,view.height))
        return ImageDocument(ID,raw,tuple(frames),state)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        raw=document.raw
        state=describe(raw)
        if document.codec_id!=ID or document.state!=state:
            raise GameAssetError('snapshot','Death Mark DDS inspection changed')
        if not replacements:
            return raw
        tiles=dict(state.plane.tiles())
        if set(replacements)-tiles.keys():
            raise GameAssetError('key','Death Mark DDS replacement tile is absent')
        stride=state.plane.width
        patch=bytearray(raw)
        for key,png in replacements.items():
            x,y,end_x,end_y=tiles[key]
            w,h,pixels=decode_png_rgba(png)
            if (w,h)!=(end_x-x,end_y-y):
                raise GameAssetError('image','Death Mark DDS replacement tile changed native geometry')
            if state.mode=='BGRA':
                native=Image.frombytes('RGBA',(w,h),pixels).tobytes('raw','BGRA')
                for row in range(h):
                    start=HEAD+((y+row)*stride+x)*4
                    patch[start:start+w*4]=native[row*w*4:(row+1)*w*4]
            else:
                blocks_w,blocks_h=(w+3)//4,(h+3)//4
                stride_bytes=((stride+3)//4)*16
                rows=tuple(HEAD+(y//4+row)*stride_bytes+(x//4)*16 for row in range(blocks_h))
                native=b''.join(raw[at:at+16*blocks_w] for at in rows)
                encoded=encode_bc3_palette_indices(native,w,h,pixels)
                for row,at in enumerate(rows):
                    patch[at:at+16*blocks_w]=encoded[row*16*blocks_w:(row+1)*16*blocks_w]
        return bytes(patch)
