# SPDX-License-Identifier: GPL-3.0-only
"""Bounded edits to the two 4-bit and one PNG Clockwork shell icon components."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import pack, unpack_from
from zlib import crc32

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


IDENTITY = 'vn_nknoevl_extra:clockwork-legacy-shell-icon'
INDEXED = 'clockwork-icon-4bit-fixed-palette-v1'
PACKED = 'clockwork-icon-rgba256-fixed-slot-v1'
PADDING = b'snKP'
PNG_HEADER = b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR'+pack('>IIBBBBB',256,256,8,6,0,0,0)
PNG_END = b'\0\0\0\0IEND\xaeB`\x82'
PNG_SIZE = 53912
PALETTE = 40
START = PALETTE+16*4


def require(ok,code,message):
    if not ok:
        raise GameAssetError(code,message)


@dataclass(frozen=True)
class Indexed:
    width: int
    stride: int
    palette: tuple
    pixels: bytes
    mask: int


def indexed(raw):
    require(type(raw) is bytes and len(raw)>=START,'bounds','Clockwork 4-bit icon is truncated')
    header,width,doubled,planes,depth,compression=unpack_from('<IiiHHI',raw)
    require((header,doubled,planes,depth,compression)==(40,width*2,1,4,0) and width in (16,32)
            and unpack_from('<I',raw,32)[0] in (0,16),'variant','Expected exact Clockwork 4-bit icon layout')
    stride=((width+7)//8)*4
    mask=START+stride*width
    mask_stride=((width+31)//32)*4
    require(len(raw)==mask+mask_stride*width,'bounds','Clockwork 4-bit icon extents differ')
    palette=tuple(bytes((raw[i+2],raw[i+1],raw[i])) for i in range(PALETTE,START,4))
    pixels=bytearray()
    for y in reversed(range(width)):
        for x in range(width):
            pair=raw[START+y*stride+x//2]
            pixels.extend(palette[(pair>>4) if x%2==0 else (pair&15)])
            pixels.append(0 if raw[mask+y*mask_stride+x//8]&(0x80>>(x%8)) else 255)
    return Indexed(width,stride,palette,bytes(pixels),mask)


def encoded_indexed(raw,stock,pixels):
    require(stock.pixels[3::4]==pixels[3::4],'alpha','Retain the original Windows icon transparency mask')
    output=bytearray(raw)
    palette={}
    for index,color in enumerate(stock.palette):
        palette.setdefault(color,index)
    for y in range(stock.width):
        for x in range(stock.width):
            index=(y*stock.width+x)*4
            desired=pixels[index:index+3]
            if desired==stock.pixels[index:index+3]:
                continue
            require(desired in palette,'palette','A pixel is outside the original 16-color icon palette')
            byte=START+(stock.width-1-y)*stock.stride+x//2
            shift=4 if x%2==0 else 0
            output[byte]=(output[byte]&~(15<<shift))|(palette[desired]<<shift)
    output=bytes(output)
    require(output[:START]==raw[:START] and output[stock.mask:]==raw[stock.mask:]
            and indexed(output).pixels==pixels,'verify','Clockwork 4-bit round trip changed the palette or mask')
    return output


def packed(raw):
    require(type(raw) is bytes and len(raw)==PNG_SIZE and raw.startswith(PNG_HEADER) and raw.endswith(PNG_END),
            'variant','Expected the exact 256x256 RGBA icon slot')
    position=8
    kinds=[]
    while position<len(raw):
        size,kind=unpack_from('>I4s',raw,position)
        stop=position+12+size
        require(stop<=len(raw),'bounds','PNG component overflows its PE resource')
        require(kind!=PADDING or not any(raw[position+8:stop-4]),'variant','Unexpected content in PNG padding')
        kinds.append(kind)
        position=stop
    data_kinds=kinds[1:-1]
    if data_kinds and data_kinds[-1]==PADDING:
        data_kinds.pop()
    require(kinds[0]==b'IHDR' and kinds[-1]==b'IEND' and data_kinds and set(data_kinds)=={b'IDAT'},
            'variant','The fixed Clockwork icon contains an unrelated PNG chunk')
    width,height,pixels=decode_png_rgba(raw)
    require((width,height)==(256,256),'geometry','Clockwork PNG icon geometry differs')
    return pixels


def encoded_packed(pixels):
    with Image.frombytes('RGBA',(256,256),pixels) as image:
        for options in ({'optimize':True},{'compress_level':9},{'compress_level':6}):
            stream=BytesIO()
            image.save(stream,'PNG',**options)
            raw=stream.getvalue()
            gap=PNG_SIZE-len(raw)
            if gap==0 or gap>=12:
                if gap:
                    payload=PADDING+bytes(gap-12)
                    block=pack('>I',gap-12)+payload+pack('>I',crc32(payload))
                    raw=raw[:-len(PNG_END)]+block+PNG_END
                require(packed(raw)==pixels,'verify','Clockwork PNG edit is not lossless')
                return raw
    raise GameAssetError('limit','The edited PNG exceeds the original Clockwork launcher resource')


class ClockworkIcon:
    api_version=1
    version='1.0.0'
    codec_id=IDENTITY
    can_write=True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and set(config)=={'variant'} and config['variant'] in (INDEXED,PACKED),
                'config','Choose the qualified Clockwork icon representation')

    def decode(self,raw,config):
        self.validate_config(config)
        stock=indexed(raw) if config['variant']==INDEXED else None
        width=stock.width if stock else 256
        pixels=stock.pixels if stock else packed(raw)
        frame=ImageFrame('frame',encode_rgba_png(width,width,pixels),width,width)
        return ImageDocument(self.codec_id,raw,(frame,),stock)

    def encode(self,document,replacements,config):
        require(type(document) is ImageDocument and document.codec_id==self.codec_id and isinstance(replacements,Mapping),
                'contract','Expected the original Clockwork icon projection')
        before=self.decode(document.raw,config)
        require(document==before and set(replacements)<={'frame'},'snapshot','Clockwork icon snapshot changed')
        if 'frame' not in replacements:
            return before.raw
        width,height,pixels=decode_png_rgba(replacements['frame'])
        frame,=before.frames
        require((width,height)==(frame.width,frame.height),'geometry','Keep the source icon dimensions')
        if pixels==decode_png_rgba(frame.png)[2]:
            return before.raw
        return encoded_indexed(before.raw,before.state,pixels) if before.state else encoded_packed(pixels)
