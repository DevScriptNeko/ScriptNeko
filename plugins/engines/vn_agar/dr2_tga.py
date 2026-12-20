# SPDX-License-Identifier: GPL-3.0-only
"""Bounded, fixed-layout Danganronpa 2 TGA images over exact AGAR input."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CODEC = 'vn_agar:dr2-tga'
VARIANT = 'dr2-tga-uncompressed-fixed-layout-v1'
CONFIG = {'variant': VARIANT}
HEADER = Struct('<BBBHHBHHHHBB')
TRUEVISION_TRAILER = b'\0'*8+b'TRUEVISION-XFILE.\0'
SHADE_TRAILER = b'\0'*8+b'SHADE(NC6)-TARGA'+b'\0'*4
MAX_PIXELS = 2*1024**2


def fail(code, message):
    raise GameAssetError(code,message)


@dataclass(frozen=True, slots=True)
class Native:
    width: int
    height: int
    channels: int
    top: bool
    start: int
    stop: int
    palette: tuple[bytes,...]


def layout(raw):
    if type(raw) is not bytes or len(raw)<HEADER.size:
        fail('header','Expected a bounded native TGA header')
    identity,colormap,kind,first,count,entry_bits,x,y,width,height,bits,descriptor = HEADER.unpack_from(raw)
    if identity or first or x or y or not width or not height or width*height>MAX_PIXELS:
        fail('variant','Expected the original Danganronpa 2 TGA image header and bounds')

    indexed = kind==1
    if indexed:
        if (colormap,bits)!=(1,8) or count not in (16,256) or entry_bits not in (24,32) or descriptor not in (0,32):
            fail('variant','Expected the original Danganronpa 2 fixed indexed TGA layout')
    elif (kind,colormap,count,entry_bits)!=(2,0,0,0) or (bits,descriptor) not in ((24,0),(32,8)):
        fail('variant','Expected the original Danganronpa 2 raw BGR or BGRA layout')

    entry_width = entry_bits//8
    start = HEADER.size+count*entry_width
    stop = start+width*height*(bits//8)
    if not stop<=len(raw)<=stop+len(SHADE_TRAILER) or raw[stop:] not in (b'',TRUEVISION_TRAILER,SHADE_TRAILER):
        fail('trailer','Expected the original pixel extent and qualified zero-offset TGA trailers')
    palette = ()
    if indexed:
        data,indices = raw[HEADER.size:start],raw[start:stop]
        if max(indices)>=count:
            fail('index','TGA pixel refers to an out-of-range palette entry')
        palette = tuple(bytes((data[i+2],data[i+1],data[i],data[i+3] if entry_width==4 else 255))
                        for i in range(0,len(data),entry_width))
    return Native(width,height,bits//8,bool(descriptor&32),start,stop,palette)


def flip_rows(raw,width,height):
    stride = width*4
    return b''.join(raw[start:start+stride] for start in range((height-1)*stride,-1,-stride))


def rgba_native(data,native):
    pixels = bytearray(native.width*native.height*4)
    if native.palette:
        for channel in range(4):
            lookup = bytes(entry[channel] for entry in native.palette).ljust(256,b'\0')
            pixels[channel::4] = data.translate(lookup)
    else:
        for channel in range(3):
            pixels[channel::4] = data[2-channel::native.channels]
        pixels[3::4] = data[3::4] if native.channels==4 else b'\xff'*(native.width*native.height)
    return bytes(pixels)


def encode_pixels(rgba,native,before):
    if native.palette:
        indices = bytearray(before)
        exact = {}
        for index,color in enumerate(native.palette):
            exact.setdefault(color,index)
        for index,old in enumerate(before):
            color = rgba[index*4:index*4+4]
            if color==native.palette[old]:
                continue
            if color not in exact:
                fail('nonrepresentable','This indexed TGA requires colors already present in its original RGBA palette')
            indices[index] = exact[color]
        return bytes(indices)

    if native.channels==3 and min(rgba[3::4])!=255:
        fail('nonrepresentable','A 24-bit native TGA requires opaque pixels')
    pixels = bytearray(len(before))
    for channel in range(3):
        pixels[channel::native.channels] = rgba[2-channel::4]
    if native.channels==4:
        pixels[3::4] = rgba[3::4]
    return bytes(pixels)


class Danganronpa2Tga:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('config','Select the qualified Danganronpa 2 fixed-layout TGA variant')

    def decode(self,raw,config):
        self.validate_config(config)
        native = layout(raw)
        rgba = rgba_native(raw[native.start:native.stop],native)
        pixels = rgba if native.top else flip_rows(rgba,native.width,native.height)
        png = encode_rgba_png(native.width,native.height,pixels)
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',png,native.width,native.height),))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id or not isinstance(replacements,Mapping):
            fail('contract','Expected a native Danganronpa 2 TGA document and frame mapping')
        raw = document.raw
        native = layout(raw)
        if not replacements:
            return raw
        if set(replacements)!={'image'}:
            fail('unknown_frame','Danganronpa 2 TGA has exactly one image frame')
        width,height,pixels = decode_png_rgba(replacements['image'])
        if (width,height)!=(native.width,native.height):
            fail('dimensions','Danganronpa 2 TGA keeps its original dimensions')
        rgba = pixels if native.top else flip_rows(pixels,width,height)
        before = raw[native.start:native.stop]
        after = encode_pixels(rgba,native,before)
        return raw[:native.start]+after+raw[native.stop:]
