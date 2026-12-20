# SPDX-License-Identifier: GPL-3.0-only
"""Dal Segno CRXB image logic for locally proved independent frames."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from PIL import Image, ImageChops
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .image import DIRECT3, CrxImageCodec, header, pixels

CODEC = 'vn_circus_crx:dal-segno-independent-sprite'
VARIANT = 'dal-segno-crxb-independent-native-frame-v1'
WRAPPER = struct.Struct('<4sII')
MAX_FRAME_BYTES = 8 * 1024**2
ALPHA_COMPLEMENT = bytes(255-i for i in range(256))
BASE_SUFFIX = bytes(2)


def rejected(code, message):
    raise GameAssetError(code, message)


def unwrap(raw):
    if type(raw) is not bytes or not WRAPPER.size < len(raw) <= MAX_FRAME_BYTES:
        rejected('limit', 'Native sprite payload exceeds its bounded view')
    tag, base_length, delta_length = WRAPPER.unpack_from(raw)
    if (tag != b'DSC1' or not 46 <= base_length <= MAX_FRAME_BYTES or delta_length < 0
            or delta_length and delta_length < 46
            or WRAPPER.size + base_length + delta_length != len(raw)):
        rejected('layout', 'Native sprite view has an invalid base or delta extent')
    return raw[WRAPPER.size:WRAPPER.size+base_length], raw[WRAPPER.size+base_length:]


def setup_image(native, mode):
    if (not 46 <= len(native) <= MAX_FRAME_BYTES or native[18:20] != mode.to_bytes(2,'little')
            or native[-2:] != BASE_SUFFIX or struct.unpack_from('<I', native,40)[0] != len(native)-44):
        rejected('layout', 'Native sprite descriptor or its exact compressed suffix is invalid')
    ordinary=bytearray(native[:-2])
    struct.pack_into('<H',ordinary,18,0)
    struct.pack_into('<I',ordinary,40,len(ordinary)-44)
    state=header(bytes(ordinary),DIRECT3)
    if state.colours != 1 or state.width * state.height > 2_000_000:
        rejected('limit', 'Native sprite view exceeds its credited direct-frame shape')
    x,y=struct.unpack_from('<hh',native,4)
    return state,(x,y,state.width,state.height)


def decode_native(state, mode, check):
    raw=pixels(state,check)
    if mode==2:
        raw[3::4] = bytes(raw[3::4]).translate(ALPHA_COMPLEMENT)
    return raw


def encode_native(state, target, mode, check):
    raw=bytearray(target)
    if mode==2:
        raw[3::4] = bytes(raw[3::4]).translate(ALPHA_COMPLEMENT)
    output=bytearray(CrxImageCodec(check).write(state,raw))
    struct.pack_into('<H',output,18,mode)
    output.extend(BASE_SUFFIX)
    struct.pack_into('<I',output,40,len(output)-44)
    return bytes(output)


def crop(x, y, width, height, base):
    bx,by,bw,bh=base
    x-=bx
    y-=by
    if x<0 or y<0 or x+width>bw or y+height>bh:
        rejected('geometry', 'Native sprite delta rectangle must lie within its base')
    return x,y,x+width,y+height


def combine(first, second, operation, inverse_alpha):
    with Image.frombytes('RGBA',first[0],bytes(first[1])) as left, Image.frombytes('RGBA',second[0],bytes(second[1])) as right:
        a=left.split()
        b=right.split()
        channels=[]
        try:
            channels.extend(operation(a[i],b[i]) for i in range(3))
            channels.append(inverse_alpha(a[3],b[3]))
            with Image.merge('RGBA',tuple(channels)) as image:
                return image.tobytes()
        finally:
            for channel in (*a,*b,*channels):
                channel.close()


@dataclass(frozen=True, slots=True)
class View:
    base_raw: bytes
    delta_raw: bytes
    display: bytes
    base_area: bytes
    width: int
    height: int


def read_view(raw, check):
    base,delta=unwrap(raw)
    base_state, base_rect=setup_image(base,0)
    base_pixels=decode_native(base_state,0,check)
    if not delta:
        return View(base,delta,bytes(base_pixels),bytes(base_pixels),base_state.width,base_state.height)
    delta_state, rect=setup_image(delta,2)
    w,h=rect[2:]
    with Image.frombytes('RGBA',base_rect[2:],bytes(base_pixels)) as image:
        with image.crop(crop(*rect,base_rect)) as clipped:
            area=clipped.tobytes()
    changes=decode_native(delta_state,2,check)
    composed=combine(((w,h),area),((w,h),changes),ImageChops.add_modulo,ImageChops.subtract_modulo)
    return View(base,delta,composed,area,w,h)


class IndependentSprite:
    api_version=1
    can_write=True
    version='1.0.0'
    codec_id=CODEC

    def __init__(self, check=lambda:None):
        self.check=check

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            rejected('config','Select the exact Dal Segno independent sprite variant')

    def decode(self, raw, config):
        self.validate_config(config)
        state=read_view(raw,self.check)
        key='native-delta-region' if state.delta_raw else 'image'
        png=encode_rgba_png(state.width,state.height,state.display)
        return ImageDocument(CODEC,raw,(ImageFrame(key,png,state.width,state.height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=CODEC or not isinstance(replacements,Mapping):
            rejected('snapshot','Sprite edit must use its exact immutable document')
        prior=self.decode(document.raw,config)
        if prior!=document:
            rejected('snapshot','Native sprite source or preview changed')
        frame,=prior.frames
        if replacements.keys()-{frame.frame_id}:
            rejected('unknown_frame','The edit does not identify the qualified sprite region')
        if frame.frame_id not in replacements:
            return prior.raw
        w,h,raster=decode_png_rgba(replacements[frame.frame_id])
        state=read_view(prior.raw,self.check)
        if (w,h)!=(state.width,state.height):
            rejected('geometry','Edits must retain the original sprite pixel extent')
        if raster==state.display:
            return prior.raw
        if state.delta_raw:
            delta_state,_=setup_image(state.delta_raw,2)
            raw=combine(((w,h),raster),((w,h),state.base_area),ImageChops.subtract_modulo,
                        lambda requested,base: ImageChops.subtract_modulo(base,requested))
            delta=encode_native(delta_state,raw,2,self.check)
            output=WRAPPER.pack(b'DSC1',len(state.base_raw),len(delta))+state.base_raw+delta
        else:
            base_state,_=setup_image(state.base_raw,0)
            base=encode_native(base_state,raster,0,self.check)
            output=WRAPPER.pack(b'DSC1',len(base),0)+base
        if read_view(output,self.check).display!=raster:
            rejected('verify','Native sprite did not preserve the requested pixels')
        return output
