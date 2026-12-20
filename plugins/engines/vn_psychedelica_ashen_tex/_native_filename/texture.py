# SPDX-License-Identifier: GPL-3.0-only
"""Original strict LE20 BGRA Texture sheets; ordinary LZ77/zlib only."""
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from threading import RLock
import struct,zlib
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png

CONFIG={'variant':'texture-le20-bgra-plain-lz77-v1'}
MAX_BYTES=128*1024**2
MAX_PIXELS=16000000
MAX_OPERATIONS=8000000
MAX_CACHE_BYTES=64*1024**2
def fail(code,message):raise GameAssetError(code,message)
def align(value,amount):return (value+amount-1)//amount*amount

@dataclass(frozen=True)
class _Snapshot:
    raw:bytes
    wrapped:bool
    header:bytes
    width:int
    height:int
    metadata:bytes
    rgba:bytes

class TextureImageCodec:
    api_version=1
    codec_id='vn_filename_texture:bgra'
    version='1.0.0'
    can_write=True
    parallel_decode=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;self._cache=OrderedDict();self._cache_bytes=0;self._lock=RLock()
    def check(self):
        if self.cancellation is not None:self.cancellation.check()
    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:fail('config','Select the explicit LE20 BGRA Texture subset')

    def lz77(self,raw,needed):
        if len(raw)<16:fail('truncated','Texture LZ77 header is truncated')
        amount,opaque,offset=struct.unpack_from('<III',raw,4)
        if amount!=needed or not 16<=offset<=len(raw):fail('compression','Texture LZ77 output or token-data extent differs from its canvas')
        # The opaque field is not given speculative semantics or rewritten.
        position=offset;tokens=0;output=bytearray()
        while len(output)<needed:
            if tokens>=MAX_OPERATIONS:fail('limit','Texture LZ77 operation budget exceeded')
            if tokens%4096==0:self.check()
            flag_index=16+tokens//8
            if flag_index>=offset:fail('truncated','Texture LZ77 flags run outside their separate region')
            reference=raw[flag_index]&(128>>(tokens%8));tokens+=1
            if reference:
                if len(raw)-position<2:fail('truncated','Texture LZ77 reference is truncated')
                distance=raw[position];count=raw[position+1]+3;position+=2
                if not 1<=distance<=len(output) or count>needed-len(output):fail('compression','Texture LZ77 backreference is invalid or overruns its canvas')
                start=len(output)-distance;period=bytes(output[start:]);output.extend((period*((count+distance-1)//distance))[:count])
            else:
                if position>=len(raw):fail('truncated','Texture LZ77 literal is truncated')
                output.append(raw[position]);position+=1
        if position!=len(raw) or 16+(tokens+7)//8!=offset:fail('trailing','Texture LZ77 has unknown token or flag bytes')
        if tokens%8 and raw[16+(tokens-1)//8]&((1<<(8-tokens%8))-1):fail('trailing','Texture LZ77 unused flag bits must be zero')
        self.check();return bytes(output)

    def unwrap(self,raw):
        if not raw.startswith(b'ZLIB'):return False,raw
        if len(raw)<14:fail('truncated','Texture ZLIB wrapper is truncated')
        amount,stored=struct.unpack_from('<II',raw,4)
        if not 40<=amount<=MAX_BYTES or stored!=len(raw)-12:fail('compression','Texture ZLIB framing or output budget differs')
        decoder=zlib.decompressobj();body=bytearray()
        try:
            for start in range(12,len(raw),65536):
                self.check();body.extend(decoder.decompress(raw[start:start+65536],amount-len(body)+1))
                if len(body)>amount or decoder.unused_data or decoder.unconsumed_tail:fail('compression','Texture ZLIB contains excess output or trailing bytes')
        except zlib.error as error:raise GameAssetError('compression','Texture ZLIB checksum or stream is invalid') from error
        if not decoder.eof or len(body)!=amount:fail('compression','Texture ZLIB exact output count or EOF differs')
        return True,bytes(body)

    def native(self,raw):
        self.check()
        if type(raw) is not bytes or not 40<=len(raw)<=MAX_BYTES:fail('limit','Texture native input exceeds its byte budget')
        with self._lock:
            cached=self._cache.get(raw)
            if cached is not None:
                self._cache.move_to_end(raw);return _Snapshot(raw,*cached[1])
        wrapped,body=self.unwrap(raw)
        if body[:20]!=b'Texture'+b' '*13 or len(body)<40 or len(body)%8:fail('variant','Only aligned LE20 Texture signatures are supported')
        section,format,flags,amount=struct.unpack_from('<IIII',body,20);width,height=struct.unpack_from('<HH',body,36);pixels=width*height
        if format!=0x4000 or flags!=0x08100000:fail('variant','Only the exact BGRA/default-loader Texture mode is supported')
        if not 1<=width<=8192 or not 1<=height<=8192 or pixels>MAX_PIXELS:fail('limit','Texture canvas dimensions exceed their budget')
        if section!=40+amount or amount>len(body)-40:fail('bounds','Texture pixel section lies outside its native body')
        data=body[40:40+amount]
        bgra=self.lz77(data,pixels*4) if data.startswith(b'LZ77') else data
        if len(bgra)!=pixels*4:fail('dimensions','Texture BGRA byte count differs from the declared canvas')
        parts=align(section,8)
        if any(body[section:parts]) or parts+28>len(body) or body[parts:parts+20]!=b'Parts'+b' '*15:fail('variant','Texture requires zero alignment and a Parts section')
        part_size,count=struct.unpack_from('<II',body,parts+20)
        if count>4096 or part_size!=28+32*count or part_size>len(body)-parts:fail('bounds','Texture Parts records exceed their exact section')
        anime=align(parts+part_size,8)
        if any(body[parts+part_size:anime]) or anime+28>len(body) or body[anime:anime+20]!=b'Anime'+b' '*15:fail('variant','Only Parts followed by an empty Anime section is supported')
        if struct.unpack_from('<I',body,anime+20)[0]!=28 or body[anime+24:anime+28]!=bytes(4):fail('variant','Nonempty or unknown Texture animation remains excluded')
        ending=anime+28
        if len(body)-ending>15 or any(body[ending:]):fail('trailing','Texture contains unqualified chunks or trailing fields')
        rgba=bytearray(len(bgra));rgba[0::4]=bgra[2::4];rgba[1::4]=bgra[1::4];rgba[2::4]=bgra[0::4];rgba[3::4]=bgra[3::4]
        facts=(wrapped,body[:40],width,height,body[parts:ending],bytes(rgba));weight=len(raw)+len(facts[-1])+len(facts[-2])+512
        if weight<=MAX_CACHE_BYTES:
            with self._lock:
                old=self._cache.pop(raw,None)
                if old is not None:self._cache_bytes-=old[0]
                while self._cache and (len(self._cache)>=2 or self._cache_bytes+weight>MAX_CACHE_BYTES):
                    _,removed=self._cache.popitem(last=False);self._cache_bytes-=removed[0]
                self._cache[raw]=(weight,facts);self._cache_bytes+=weight
        self.check();return _Snapshot(raw,*facts)

    def decode(self,raw,config):
        self.validate_config(config);state=self.native(raw)
        png=encode_rgba_png(state.width,state.height,state.rgba)
        return ImageDocument(self.codec_id,raw,(ImageFrame('sheet',png,state.width,state.height),),state=state)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or type(document.codec_id) is not str or document.codec_id!=self.codec_id
            or type(document.api_version) is not int or document.api_version!=1 or type(document.frames) is not tuple
            or len(document.frames)!=1 or type(document.state) is not _Snapshot or not isinstance(replacements,Mapping)):
            fail('snapshot','Texture encoding requires its original validated image snapshot')
        canonical=self.native(document.raw);state=document.state
        if (type(state.raw) is not bytes or type(state.wrapped) is not bool or type(state.header) is not bytes
            or type(state.width) is not int or type(state.height) is not int or type(state.metadata) is not bytes
            or type(state.rgba) is not bytes or state!=canonical):fail('snapshot','Texture private snapshot was changed')
        state=canonical
        frame=document.frames[0]
        if (type(frame) is not ImageFrame or type(frame.frame_id) is not str or frame.frame_id!='sheet' or type(frame.png) is not bytes
            or type(frame.width) is not int or frame.width!=state.width or type(frame.height) is not int or frame.height!=state.height
            or frame.state is not None or decode_png_rgba(frame.png)!=(state.width,state.height,state.rgba)):
            fail('snapshot','Texture sheet view or geometry was changed')
        if set(replacements)-{'sheet'}:fail('unknown_frame','Texture replacement references an unknown sheet')
        if not replacements:return state.raw
        replacement=replacements['sheet']
        if type(replacement) is not bytes:fail('contract','Texture replacement must be immutable PNG bytes')
        width,height,pixels=decode_png_rgba(replacement)
        if (width,height)!=(state.width,state.height):fail('dimensions','Texture replacements must retain the original canvas')
        if pixels==state.rgba:return state.raw
        bgra=bytearray(len(pixels));bgra[0::4]=pixels[2::4];bgra[1::4]=pixels[1::4];bgra[2::4]=pixels[0::4];bgra[3::4]=pixels[3::4]
        if bgra[:4]==b'LZ77':fail('nonrepresentable','These first BGRA pixel bytes would be mistaken for native compression')
        header=bytearray(state.header);section=40+len(bgra);struct.pack_into('<I',header,20,section);struct.pack_into('<I',header,32,len(bgra))
        body=bytes(header)+bytes(bgra)+bytes(align(section,8)-section)+state.metadata
        body+=bytes(align(len(body),16)-len(body));self.check()
        if state.wrapped:
            compressed=zlib.compress(body,9);output=b'ZLIB'+struct.pack('<II',len(body),len(compressed))+compressed
        else:output=body
        if len(output)>MAX_BYTES:fail('limit','Texture native output exceeds its byte budget')
        again=self.native(output)
        if again.rgba!=pixels or again.metadata!=state.metadata or again.header[:20]!=state.header[:20] or again.header[24:32]!=state.header[24:32] or again.header[36:40]!=state.header[36:40]:
            fail('contract','Texture writer did not retain the exact requested pixels and native metadata')
        return output
