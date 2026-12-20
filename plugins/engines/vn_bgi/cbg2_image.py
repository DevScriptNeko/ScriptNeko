# SPDX-License-Identifier: GPL-3.0-only
"""Exact CBG2 display; changed pixels promote losslessly to the gated CBG1 loader.

Use only with the API2 package that requires the exact reviewed native loader.
This is explicitly a representation change, not a CBG2 coefficient encoder.
"""
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from threading import RLock
import struct
import importlib.util
from scriptneko.sdk import ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png
from .archive import _canonical_equal
from .cbg1 import Cbg1ImageCodec,_represent,_varint,fail

VARIANT='making-lovers-cbg2-unitquant-promote-cbg1-v1'
MAX_PIXELS=4194304


@dataclass(frozen=True)
class Snapshot:
    width:int
    height:int
    rgba:bytes


def pack_cbg1(header,width,height,rgba,check=lambda:None):
    """Original row-bounded vector arithmetic for the qualified CBG1 prediction."""
    try:import numpy as np
    except ImportError:fail('dependency','Install the ScriptNeko game-assets extra for native CBG2 promotion')
    residual=bytearray(width*height*4)
    previous=np.zeros((width,4),dtype=np.uint16)
    pixels=np.frombuffer(rgba,dtype=np.uint8).reshape(height,width,4)
    for y in range(height):
        check()
        row=pixels[y,:, [2,1,0,3]].T.astype(np.uint16)
        left=np.zeros_like(row);left[1:]=row[:-1]
        prediction=(left+previous)//2 if y else left
        if y:prediction[0]=previous[0]
        residual[y*width*4:(y+1)*width*4]=(row-prediction).astype(np.uint8).tobytes()
        previous=row
    payload=_varint(len(residual))+residual
    result=bytearray(header[:48]);result[46:48]=b'\x01\0'
    struct.pack_into('<I',result,32,len(payload));struct.pack_into('<I',result,40,256);result[44:46]=bytes(2)
    return bytes(result)+_represent(bytes([1])*256,struct.unpack_from('<I',result,36)[0],encode=True)+payload


class Cbg2PromotingImage:
    api_version,version,can_write,parallel_decode=1,'1.0.0',True,True
    codec_id='vn_bgi:cbg2-exact-promote-cbg1'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;self.cache=OrderedDict();self.cache_bytes=0;self.lock=RLock();self.cbg1=Cbg1ImageCodec(cancellation)

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping):fail('config','An explicit CBG2 promotion configuration is required')
        seen=False
        for number,key in enumerate(config):
            if number or type(key) is not str or key!='variant':fail('config','Select the exact-loader-gated Making*Lovers CBG2 promotion variant')
            value=config[key]
            if type(value) is not str or value!=VARIANT:fail('config','Unknown CBG2 promotion variant')
            seen=True
        if not seen:fail('config','Select the explicit CBG2 promotion variant')
        if importlib.util.find_spec('numpy') is None:fail('dependency','Install the ScriptNeko game-assets extra for native CBG2 promotion')

    def pixels(self,raw):
        if type(raw) is not bytes or not 48<=len(raw)<=128*1024**2:fail('limit','Bounded native CBG bytes required')
        w,h,bpp=struct.unpack_from('<HHI',raw,16)
        if not (w and h and w*h<=MAX_PIXELS and bpp==32):fail('limit','CBG promotion is limited to one bounded BGRA32 view')
        with self.lock:
            old=self.cache.get(raw)
            if old is not None:
                self.cache.move_to_end(raw);return old[1]
        if raw[46:48]==b'\x01\0':
            state=self.cbg1.native(raw);value=(state.width,state.height,state.rgba)
        else:
            from .cbg2 import native
            value=native(raw,self.check)
        weight=len(raw)+len(value[2])+256
        if weight<=64*1024**2:
            with self.lock:
                old=self.cache.pop(raw,None)
                if old:self.cache_bytes-=old[0]
                while self.cache and (len(self.cache)>=2 or self.cache_bytes+weight>64*1024**2):
                    _,old=self.cache.popitem(last=False);self.cache_bytes-=old[0]
                self.cache[raw]=(weight,value);self.cache_bytes+=weight
        return value

    def decode(self,raw,config):
        self.validate_config(config);self.check();w,h,rgba=self.pixels(raw)
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',encode_rgba_png(w,h,rgba),w,h),),Snapshot(w,h,rgba))

    def encode(self,document,replacements,config):
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id:fail('snapshot','Expected original gated CBG image')
        original=document.raw;baseline=self.decode(original,{'variant':VARIANT})
        if not _canonical_equal(document,baseline):fail('snapshot','Native gated CBG snapshot changed')
        self.validate_config(config)
        if not isinstance(replacements,Mapping):fail('mapping','Expected a single native frame map')
        targets={}
        for key,value in replacements.items():
            if type(key) is not str or key!='image' or key in targets or type(value) is not bytes:fail('mapping','Invalid gated CBG frame target')
            targets[key]=value
        if not _canonical_equal(document,baseline):fail('snapshot','Native gated CBG changed during callbacks')
        if not targets:return original
        w,h,pixels=decode_png_rgba(targets['image'])
        if (w,h)!=(baseline.state.width,baseline.state.height):fail('dimensions','Native CBG geometry must remain unchanged')
        if pixels==baseline.state.rgba:return original
        result=self.write_pixels(original,w,h,baseline.state.rgba,pixels)
        if self.pixels(result)!=(w,h,pixels):fail('image','Native CBG encoding changed requested pixels')
        if not _canonical_equal(document,baseline):fail('snapshot','Native gated CBG changed during callbacks')
        return result


    def write_pixels(self, original, width, height, baseline, pixels):
        return pack_cbg1(original, width, height, pixels, self.check)


class Cbg2StockColorAlphaImage(Cbg2PromotingImage):
    """Use CBG2 for transparency edits and guarded lossless CBG1 for RGB edits."""

    codec_id = 'vn_bgi:cbg2-stock-color-alpha'

    def write_pixels(self, original, width, height, baseline, pixels):
        from .cbg2_alpha import try_same_format

        native = try_same_format(original, width, height, baseline, pixels, self.check)
        if native is not None:
            return native
        return super().write_pixels(original, width, height, baseline, pixels)
