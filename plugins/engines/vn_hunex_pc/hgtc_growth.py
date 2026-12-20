# SPDX-License-Identifier: GPL-3.0-only
"""Separate native HGTC route with lossless indexed/RGB to BGRA32 promotion.

Mode 4/5 uses the installed class-5 BGRA upload path. All original data and
opaque row fields survive; promoted payloads append and only typed image
flags/palette/offset fields change. The legacy palette codec stays unchanged.
"""
from collections.abc import Mapping
from struct import Struct,pack_into
from PIL import Image
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,encode_rgba_png,decode_png_rgba

ID='vn_hunex_pc:hgtc-lossless-rgba'
VARIANT='hgtc-pc-native-rgba-promotion-v1'
ROW=Struct('<8I')
MAX_NATIVE=256*1024**2
MAX_PIXELS=8_300_000
MAX_FRAMES=256
MODES={4:4,5:4,8:3,0x20:1,0x21:1}


def fail(code,message):raise GameAssetError(code,message)


def layout(header,actual_size):
    if(type(header)is not bytes or not 32<=actual_size<=MAX_NATIVE
        or len(header)<32 or header[:8]!=b'HGTC\0\0\1\0'):
        fail('variant','Expected bounded native PC HGTC data')
    count=int.from_bytes(header[8:12],'little');start=32+count*ROW.size
    if not 1<=count<=MAX_FRAMES or len(header)<start:fail('bounds','Unknown HGTC frame table')
    frames=[];palettes=set()
    for ordinal in range(count):
        _,dimensions,display,flags,aux,offset,_,_=ROW.unpack_from(header,32+ordinal*ROW.size)
        w,h=dimensions&65535,dimensions>>16;dw,dh=display&65535,display>>16
        stride=MODES.get(flags>>24,0);end=offset+w*h*stride
        if(flags&0xffffff or not stride or not 1<=dw<=w<=8192 or not 1<=dh<=h<=8192
            or w*h>MAX_PIXELS or not start<=offset<end<=actual_size):
            fail('variant','Unqualified native HGTC frame layout')
        if stride==1:
            if not start<=aux<=actual_size-1024:fail('bounds','Native HGTC palette extends outside its body')
            palettes.add((aux,aux+1024))
        elif aux:fail('variant','Direct-color HGTC frame has an unknown auxiliary payload')
        frames.append((offset,end,w,h,stride,aux))
    intervals=sorted([*(f[:2]for f in frames),*palettes])
    if any(a[1]>b[0]for a,b in zip(intervals,intervals[1:])):fail('bounds','Native HGTC payloads overlap')
    return tuple(frames)


class HgtcGrowingRgba:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping)or dict(config)!={'variant':VARIANT}:
            fail('config','Select the separate native HGTC lossless RGBA route')

    def decode(self,raw,config):
        self.validate_config(config)
        if type(raw)is not bytes:fail('contract','Expected immutable HGTC bytes')
        frames=[]
        for ordinal,(offset,end,w,h,stride,aux)in enumerate(layout(raw,len(raw))):
            if stride==1:
                with Image.frombytes('P',(w,h),raw[offset:end])as indexed:
                    indexed.putpalette(raw[aux:aux+1024],'BGRA')
                    with indexed.convert('RGBA')as decoded:pixels=decoded.tobytes()
            else:
                mode='RGBA'if stride==4 else'RGB'
                with Image.frombytes(mode,(w,h),raw[offset:end],'raw','BGRA'if stride==4 else'RGB')as source:
                    with source.convert('RGBA')as decoded:pixels=decoded.tobytes()
            frames.append(ImageFrame(f'texture-{ordinal:02d}',encode_rgba_png(w,h,pixels),w,h))
        return ImageDocument(ID,raw,tuple(frames))

    def encode(self,document,replacements,config):
        if type(document)is not ImageDocument or not isinstance(replacements,Mapping):
            fail('snapshot','Expected a native HGTC image snapshot')
        current=self.decode(document.raw,config)
        if document!=current or len(replacements)>len(current.frames):fail('snapshot','Native HGTC snapshot changed')
        try:
            changes=dict(replacements)
            if dict(replacements)!=changes:fail('conflict','Native image target mapping changed')
        except(RuntimeError,ValueError,TypeError,KeyError)as error:
            raise GameAssetError('conflict','Unstable image targets')from error
        known={f.frame_id for f in current.frames}
        if any(type(k)is not str or k not in known for k in changes):fail('unknown_frame','Unknown HGTC image view')
        result=bytearray(current.raw)
        for ordinal,(frame,fields)in enumerate(zip(current.frames,layout(current.raw,len(current.raw)),strict=True)):
            if frame.frame_id not in changes:continue
            offset,end,w,h,stride,aux=fields
            width,height,pixels=decode_png_rgba(changes[frame.frame_id])
            if(width,height)!=(w,h):fail('bounds','Native HGTC target dimensions changed')
            if pixels==decode_png_rgba(frame.png)[2]:continue
            with Image.frombytes('RGBA',(w,h),pixels)as image:bgra=image.tobytes('raw','BGRA')
            if stride==4:result[offset:end]=bgra
            else:
                padding=-len(result)%64
                if len(result)+padding+len(bgra)>MAX_NATIVE:fail('limit','Promoted HGTC body exceeds its separate bound')
                result.extend(bytes(padding));at=len(result);result.extend(bgra)
                old_mode=ROW.unpack_from(current.raw,32+ordinal*ROW.size)[3]>>24
                # The existing low mode bit is retained. Both native 4 and 5
                # use the same reviewed class-5 BGRA byte-order path.
                pack_into('<III',result,32+ordinal*ROW.size+12,(4|(old_mode&1))<<24,0,at)
        if dict(replacements)!=changes:fail('conflict','Image target mapping changed during rendering')
        output=bytes(result);layout(output,len(output));return output
