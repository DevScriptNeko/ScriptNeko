# SPDX-License-Identifier: GPL-3.0-only
"""Exact 32-bit DIB Windows cursor used by the pinned Cupid Parasite Windows release."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import ImageDocument, ImageFrame, GameAssetError, encode_rgba_png, decode_png_rgba

VARIANT = 'cur-one-48x48-bgra-dib-v1'
WIDTH = HEIGHT = 48
PIXEL_START = 62
PIXEL_END = PIXEL_START + WIDTH * HEIGHT * 4
TOTAL = PIXEL_END + 384

@dataclass(frozen=True)
class State:
    raw: bytes
    pixels: bytes
    frame: ImageFrame

class CupidPointer:
    api_version=1
    codec_id='vn_cupid_rtex2:cursor'
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Expected exact single-frame BGRA cursor variant')

    def decode(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)!=TOTAL or raw[:10]!=b'\0\0\2\0\1\0\x30\x30\0\0':
            raise GameAssetError('variant','Cursor header or exact byte length differs')
        hot_x,hot_y,length,offset=struct.unpack_from('<HHII',raw,10)
        if (hot_x,hot_y)!=(2,3) or length!=TOTAL-22 or offset!=22:
            raise GameAssetError('variant','Cursor hotspot or entry extent differs')
        size,width,height,planes,bpp,compression,image_size=struct.unpack_from('<IiiHHII',raw,22)
        if (size,width,height,planes,bpp,compression,image_size)!=(40,48,96,1,32,0,0):
            raise GameAssetError('variant','Expected 32-bit uncompressed DIB and AND mask')
        pixels=bytearray(WIDTH*HEIGHT*4)
        for y in range(HEIGHT):
            for x in range(WIDTH):
                src=PIXEL_START+((HEIGHT-1-y)*WIDTH+x)*4
                dst=(y*WIDTH+x)*4
                blue,green,red,alpha=raw[src:src+4]
                pixels[dst:dst+4]=(red,green,blue,alpha)
        pixels=bytes(pixels)
        frame=ImageFrame('cursor',encode_rgba_png(WIDTH,HEIGHT,pixels),WIDTH,HEIGHT)
        return ImageDocument(self.codec_id,raw,(frame,),State(raw,pixels,frame))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id!=self.codec_id
                or type(document.state) is not State or not isinstance(replacements,Mapping)):
            raise GameAssetError('contract','Expected original cursor snapshot and replacements')
        canonical=self.decode(document.raw,config)
        if document.raw!=canonical.raw or document.frames!=canonical.frames or document.state!=canonical.state:
            raise GameAssetError('snapshot','Cursor source snapshot differs')
        if set(replacements)-{'cursor'}:
            raise GameAssetError('key','Unknown cursor frame')
        selected=replacements.get('cursor')
        if selected is None or selected==canonical.frames[0].png:
            return canonical.raw
        width,height,pixels=decode_png_rgba(selected)
        if (width,height)!=(WIDTH,HEIGHT):
            raise GameAssetError('geometry','Cursor replacement must remain 48x48')
        if all(pixels[i:i+4]==canonical.state.pixels[i:i+4] for i in range(0,len(pixels),4)):
            return canonical.raw
        if any(pixels[i+3]!=canonical.state.pixels[i+3] for i in range(0,len(pixels),4)):
            raise GameAssetError('alpha','Cursor alpha and AND mask must remain consistent')
        output=bytearray(canonical.raw)
        for y in range(HEIGHT):
            for x in range(WIDTH):
                src=(y*WIDTH+x)*4
                dst=PIXEL_START+((HEIGHT-1-y)*WIDTH+x)*4
                red,green,blue,alpha=pixels[src:src+4]
                output[dst:dst+4]=(blue,green,red,alpha)
        output=bytes(output)
        fresh=self.decode(output,config)
        if fresh.state.pixels!=pixels or output[:PIXEL_START]!=canonical.raw[:PIXEL_START] or output[PIXEL_END:]!=canonical.raw[PIXEL_END:]:
            raise GameAssetError('verify','Native cursor readback or metadata differs')
        return output
