# SPDX-License-Identifier: GPL-3.0-only
"""Original strict EPA mode1 BGR/BGRA implementation from documented facts."""
from collections.abc import Mapping
from collections import OrderedDict
from dataclasses import dataclass
from threading import RLock
import struct

from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png

CONFIG={'variant':'epa-mode1-planar-bgr-bgra-literals-v1'}
MAX_BYTES=128*1024**2
MAX_PIXELS=16000000
MAX_OPERATIONS=8000000
MAX_CACHE_BYTES=64*1024**2


def fail(code,message):raise GameAssetError(code,message)


@dataclass(frozen=True)
class _Snapshot:
    raw:bytes
    header:bytes
    width:int
    height:int
    color:int
    rgba:bytes


class EPAImageCodec:
    api_version=1
    codec_id='vn_pjadv:epa'
    version='1.0.0'
    can_write=True
    parallel_decode=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation
        self._cache=OrderedDict();self._cache_bytes=0;self._lock=RLock()

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('config','Select the explicit mode1 planar BGR/BGRA EPA subset')

    def native(self,raw):
        self.check()
        if type(raw) is not bytes or not 16<=len(raw)<=MAX_BYTES:fail('limit','EPA native input exceeds its byte budget')
        if raw[:4]!=b'EP\x01\x01' or raw[4] not in (1,2) or raw[5:8]!=bytes(3):
            fail('variant','Only mode1 EPA with zero reserved bytes and BGR24/BGRA32 is supported')
        width,height=struct.unpack_from('<II',raw,8);pixels=width*height
        if not 1<=width<=8192 or not 1<=height<=8192 or pixels>MAX_PIXELS:
            fail('limit','EPA dimensions exceed the bounded native canvas')
        with self._lock:
            cached=self._cache.get(raw)
            if cached is not None:
                self._cache.move_to_end(raw)
                # All retained values are immutable builtins; the returned
                # mutable-via-object.__setattr__ snapshot is always new.
                return _Snapshot(raw,*cached[1])
        channels=3 if raw[4]==1 else 4;needed=pixels*channels
        # Opcode distances are geometry-relative storage facts, not image
        # predictions, source code or an external decoder invocation.
        distances={1:1,2:width,3:width+1,4:2,5:width-1,6:2*width,7:3,
                   8:2*width+2,9:width+2,10:2*width+1,11:2*width-1,
                   12:2*width-2,13:width-2,14:3*width,15:4}
        output=bytearray();position=16;operations=0
        while len(output)<needed:
            operations+=1
            if operations>MAX_OPERATIONS:fail('limit','EPA compressed operation budget exceeded')
            if operations%4096==0:self.check()
            if position>=len(raw):fail('truncated','EPA compressed channel data is truncated')
            token=raw[position];position+=1;kind=token>>4
            if kind==0:
                count=token
                if not count or count>needed-len(output) or count>len(raw)-position:
                    fail('compression','EPA literal run is empty, truncated or overflows the canvas')
                output.extend(raw[position:position+count]);position+=count
            else:
                count=token&7
                if token&8:
                    if position>=len(raw):fail('truncated','EPA extended run is truncated')
                    count=count*256+raw[position];position+=1
                distance=distances[kind]
                if not count or count>needed-len(output) or not 1<=distance<=len(output):
                    fail('compression','EPA backreference is empty, invalid or exceeds the canvas')
                start=len(output)-distance
                if count<=distance:output.extend(output[start:start+count])
                else:
                    period=bytes(output[start:])
                    output.extend((period*((count+distance-1)//distance))[:count])
        if position!=len(raw):fail('trailing','EPA has unqualified bytes after its native channel data')
        self.check()
        rgba=bytearray(pixels*4)
        rgba[0::4]=output[pixels*2:pixels*3]
        rgba[1::4]=output[pixels:pixels*2]
        rgba[2::4]=output[:pixels]
        rgba[3::4]=output[pixels*3:] if channels==4 else b'\xff'*pixels
        rgba=bytes(rgba);weight=len(raw)+len(rgba)+256
        if weight<=MAX_CACHE_BYTES:
            facts=(raw[:16],width,height,raw[4],rgba)
            with self._lock:
                old=self._cache.pop(raw,None)
                if old is not None:self._cache_bytes-=old[0]
                while self._cache and (len(self._cache)>=2 or self._cache_bytes+weight>MAX_CACHE_BYTES):
                    _,removed=self._cache.popitem(last=False);self._cache_bytes-=removed[0]
                self._cache[raw]=(weight,facts);self._cache_bytes+=weight
        return _Snapshot(raw,raw[:16],width,height,raw[4],rgba)

    def decode(self,raw,config):
        self.validate_config(config);state=self.native(raw)
        png=encode_rgba_png(state.width,state.height,state.rgba)
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',png,state.width,state.height),),state=state)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or type(document.codec_id) is not str or document.codec_id!=self.codec_id
                or type(document.api_version) is not int or document.api_version!=1
                or type(document.state) is not _Snapshot or type(document.frames) is not tuple
                or len(document.frames)!=1 or not isinstance(replacements,Mapping)):
            fail('snapshot','EPA encoding requires its original image snapshot')
        canonical=self.native(document.raw);state=document.state
        if (type(state.raw) is not bytes or type(state.header) is not bytes
                or type(state.width) is not int or type(state.height) is not int or type(state.color) is not int
                or type(state.rgba) is not bytes or state!=canonical):
            fail('snapshot','EPA native snapshot was changed')
        frame=document.frames[0]
        if (type(frame) is not ImageFrame or type(frame.frame_id) is not str or frame.frame_id!='image'
                or type(frame.width) is not int or frame.width!=state.width
                or type(frame.height) is not int or frame.height!=state.height or frame.state is not None
                or type(frame.png) is not bytes or decode_png_rgba(frame.png)!=(state.width,state.height,state.rgba)):
            fail('snapshot','EPA image view was changed')
        if set(replacements)-{'image'}:fail('unknown_frame','EPA replacement references an unknown image')
        if not replacements:return document.raw
        replacement=replacements['image']
        if type(replacement) is not bytes:fail('contract','EPA replacement must be immutable PNG bytes')
        width,height,pixels=decode_png_rgba(replacement)
        if (width,height)!=(state.width,state.height):fail('dimensions','EPA replacement must retain native canvas dimensions')
        if pixels==state.rgba:return document.raw
        if state.color==1 and pixels[3::4]!=b'\xff'*(width*height):fail('nonrepresentable','EPA BGR24 cannot represent alpha changes')
        planar=pixels[2::4]+pixels[1::4]+pixels[0::4]
        if state.color==2:planar+=pixels[3::4]
        encoded=bytearray(state.header)
        for position in range(0,len(planar),15):
            if position%61440==0:self.check()
            block=planar[position:position+15];encoded.append(len(block));encoded.extend(block)
        if len(encoded)>MAX_BYTES:fail('limit','EPA literal-only output exceeds its byte budget')
        output=bytes(encoded);again=self.native(output)
        if again.header!=state.header or again.rgba!=pixels:fail('contract','EPA native writer did not preserve the requested exact pixels')
        return output
