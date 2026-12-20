# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-size replacement of Chrono's unsigned 16×16 PE shell icon RGB plane."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import unpack_from

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CONFIG = {'variant':'chrono-shell-16x16-24bpp-and-mask-v1'}
WIDTH, PIXELS, MASK = 16, 40, 808
HEADER = (40,16,32,1,24,0,0,3780,3780,0,0)


@dataclass(frozen=True)
class Icon:
    pixels: bytes


def info(raw):
    if type(raw) is not bytes or len(raw)!=872 or unpack_from('<IiiHHIIiiII',raw)!=HEADER:
        raise GameAssetError('geometry','Expected the exact 16×16 uncompressed Chrono shell DIB')
    pixels=bytearray()
    for y in reversed(range(WIDTH)):
        row=PIXELS+y*WIDTH*3
        for x in range(WIDTH):
            blue,green,red=raw[row+x*3:row+x*3+3]
            alpha=0 if raw[MASK+y*4+x//8] & (0x80>>(x%8)) else 255
            pixels.extend((red,green,blue,alpha))
    return Icon(bytes(pixels))


class ChronoShellIcon:
    api_version,version,codec_id,can_write=1,'1.0.0','vn_chrono_shell_icon:mainicon-dib',True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Use the exact Chrono shell icon DIB')

    def decode(self,raw,config):
        self.validate_config(config)
        state=info(raw)
        frame=ImageFrame('frame',encode_rgba_png(WIDTH,WIDTH,state.pixels),WIDTH,WIDTH)
        return ImageDocument(self.codec_id,raw,(frame,),state=state)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping) or set(replacements)-{'frame'}:
            raise GameAssetError('contract','Use the exact shell icon snapshot and frame')
        stock=self.decode(document.raw,config)
        if stock!=document or stock.state!=document.state:
            raise GameAssetError('snapshot','Chrono shell icon snapshot changed')
        if not replacements:
            return stock.raw
        width,height,pixels=decode_png_rgba(replacements['frame'])
        if (width,height)!=(WIDTH,WIDTH):
            raise GameAssetError('geometry','Keep the original 16×16 icon dimensions')
        if pixels[3::4]!=stock.state.pixels[3::4]:
            raise GameAssetError('alpha','Keep the original Windows AND mask')
        raw=bytearray(stock.raw)
        for pos in range(WIDTH*WIDTH):
            y,x=divmod(pos,WIDTH)
            source=4*pos
            if not pixels[source+3] and pixels[source:source+3]!=stock.state.pixels[source:source+3]:
                raise GameAssetError('alpha','Keep RGB underneath transparent mask pixels')
            destination=PIXELS+((WIDTH-1-y)*WIDTH+x)*3
            red,green,blue=pixels[source:source+3]
            raw[destination:destination+3]=bytes((blue,green,red))
        revised=bytes(raw)
        if info(revised).pixels!=pixels or revised[:PIXELS]!=stock.raw[:PIXELS] or revised[MASK:]!=stock.raw[MASK:]:
            raise GameAssetError('verify','Native RGB, header or Windows mask differed after reparse')
        return revised
