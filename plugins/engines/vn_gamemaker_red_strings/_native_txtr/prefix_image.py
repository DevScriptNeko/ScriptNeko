# SPDX-License-Identifier: GPL-3.0-only
"""Original fixed-PNG-prefix adapter; no slot growth, relocation or game execution."""
from dataclasses import dataclass
from io import BytesIO
import struct
import zlib
from PIL import Image
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,RasterImageCodec,decode_png_rgba
from .prefix_wire import MAX_PNG,fields,fit_prefix,mapping,merge_idat,png_info,require

VARIANT='rgba8-fixed-png-prefix-private-ancillary-v1'
CODEC_ID='vn_gamemaker_txtr:txtr-fixed-png'


class _BoundedPNG(BytesIO):
    """Pillow must fail before emitting a PNG beyond the native prefix limit."""
    def write(self,raw):
        require(self.tell()+len(raw)<=MAX_PNG,'limit','Recompressed PNG exceeds32MiB')
        return super().write(raw)


def _compress_png(raw,level,check):
    """Re-encode already validated RGBA pixels without touching source metadata."""
    png_info(raw,check)
    output=_BoundedPNG()
    try:
        with Image.open(BytesIO(raw)) as image:
            require(image.format=='PNG' and image.mode=='RGBA','image','Expected an RGBA PNG')
            image.load();check()
            image.save(output,format='PNG',compress_level=level)
    except GameAssetError:
        raise
    except (OSError,ValueError,SyntaxError) as error:
        raise GameAssetError('image','Unable to recompress the native PNG') from error
    result=output.getvalue();png_info(result,check)
    return result


def _zero_filter_png(raw,check):
    """Encode bounded RGBA rows without filters before the final fit test.

    Both filtered and unfiltered PNGs are standard. Some native atlases use
    no filters and compress substantially better without Pillow's adaptive
    choices. Source metadata is merged separately, never synthesized here.
    """
    width,height,_,_=png_info(raw,check)
    try:
        with Image.open(BytesIO(raw)) as image:
            require(image.format=='PNG' and image.mode=='RGBA' and image.size==(width,height),
                    'image','Expected an RGBA PNG with the original canvas')
            image.load();pixels=image.tobytes()
    except GameAssetError:
        raise
    except (OSError,ValueError,SyntaxError) as error:
        raise GameAssetError('image','Unable to decode PNG rows for recompression') from error
    stride=width*4
    require(len(pixels)==stride*height,'image','RGBA data length differs from its canvas')
    compressor=zlib.compressobj(9);payload=bytearray()
    for row in range(height):
        if row%16==0:check()
        fragment=compressor.compress(b'\0'+pixels[row*stride:(row+1)*stride])
        require(len(payload)+len(fragment)<=MAX_PNG-57,'nonrepresentable','Recompressed PNG cannot fit')
        payload.extend(fragment)
    fragment=compressor.flush()
    require(len(payload)+len(fragment)<=MAX_PNG-57,'nonrepresentable','Recompressed PNG cannot fit')
    payload.extend(fragment)
    data=bytes(payload);kind=b'IDAT'
    chunk=struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    result=raw[:33]+chunk+b'\0\0\0\0IEND\xaeB`\x82'
    png_info(result,check)
    return result


@dataclass(frozen=True)
class _Bound:
    raw:bytes
    frames:tuple


def configuration(config):
    values=dict(mapping(config,2))
    require(set(values)=={'variant'} and type(values['variant']) is str and values['variant']==VARIANT,
        'config','Select the explicit fixed PNG-prefix RGBA8 image variant')
    return VARIANT


def frame_facts(frame):
    key,png,width,height,state=fields(frame,ImageFrame,('frame_id','png','width','height','state'))
    require(type(key) is str and 0<len(key)<=64 and type(png) is bytes and 33<=len(png)<=MAX_PNG,
        'contract','Image frame identity or immutable PNG bytes are invalid')
    require(type(width) is int and type(height) is int and 0<width<=2048 and 0<height<=2048,'limit','Image view exceeds2048 per axis')
    values=dict(mapping(state,5))
    require(set(values)=={'format','x','y','native_width','native_height'} and type(values['format']) is str and values['format']=='png')
    positions=tuple(values[name] for name in ('x','y','native_width','native_height'))
    require(all(type(item) is int for item in positions) and positions[0]>=0 and positions[1]>=0
        and width+positions[0]<=positions[2]<=4096 and height+positions[1]<=positions[3]<=4096)
    return (key,png,width,height,*positions)


def validate_facts(facts):
    require(type(facts) is tuple and 1<=len(facts)<=4)
    total=0;keys=set()
    for row in facts:
        require(type(row) is tuple and len(row)==8 and type(row[0]) is str and 0<len(row[0])<=64
            and type(row[1]) is bytes and 33<=len(row[1])<=MAX_PNG and all(type(item) is int for item in row[2:]))
        require(row[0] not in keys);keys.add(row[0]);total+=len(row[1])
    require(total<=128*1024**2,'limit','Image views exceed128MiB encoded aggregate')
    return facts


def document_facts(document,codec_id):
    identity,raw,frames,state,api=fields(document,ImageDocument,('codec_id','raw','frames','state','api_version'))
    require(type(identity) is str and identity==codec_id and type(api) is int and api==1)
    require(type(raw) is bytes and 57<=len(raw)<=MAX_PNG and type(frames) is tuple and 1<=len(frames)<=4)
    facts=validate_facts(tuple(frame_facts(frame) for frame in frames))
    original,expected=fields(state,_Bound,('raw','frames'))
    require(type(original) is bytes and 57<=len(original)<=MAX_PNG)
    expected=validate_facts(expected)
    require(raw==original and facts==expected,'contract','Original image snapshot was modified')
    return (identity,raw,facts,original,expected,api)


class FixedPrefixPNG:
    api_version=1
    codec_id=CODEC_ID
    version='1.0.0'
    can_write=True
    # Serial bulk import avoids multiplying native Pillow allocations.
    parallel_decode=False

    def __init__(self,check=lambda:None):self.check=check

    def validate_config(self,config):configuration(config)

    def decode(self,raw,config):
        configuration(config);png_info(raw,self.check)
        native=RasterImageCodec(self.codec_id,version=self.version).decode(raw,{'format':'png'})
        facts=validate_facts(tuple(frame_facts(frame) for frame in native.frames))
        self.check()
        return ImageDocument(self.codec_id,raw,native.frames,state=_Bound(raw,facts))

    def encode(self,document,replacements,config):
        # Capture the original typed public graph before any cancellation or
        # supplied stream/callback can coherently replace it.
        initial=document_facts(document,self.codec_id)
        configuration(config)
        targets=dict(mapping(replacements,4))
        keys={row[0] for row in initial[2]}
        require(set(targets)<=keys,'unknown_frame','Replacement references an unknown image view')
        require(all(type(value) is bytes and 33<=len(value)<=MAX_PNG for value in targets.values()),
            'contract','Image targets must be immutable bounded PNG bytes')
        require(sum(map(len,targets.values()))<=128*1024**2,'limit','Image targets exceed128MiB')
        self.check();require(document_facts(document,self.codec_id)==initial,'contract','Original image snapshot changed')
        # Reparse frozen source bytes into a private SDK graph. The caller's
        # opaque/native state is never passed to the raster encoder.
        codec=RasterImageCodec(self.codec_id,version=self.version)
        fresh=codec.decode(initial[1],{'format':'png'})
        require(tuple(frame_facts(frame) for frame in fresh.frames)==initial[2],'contract','Image views differ from their frozen source')
        result=codec.encode(fresh,targets,{'format':'png'})
        del fresh
        if result!=initial[1]:
            rendered=result
            merged=merge_idat(initial[1],rendered,self.check)
            try:
                result=fit_prefix(merged,len(initial[1]),self.check)
            except GameAssetError as error:
                if error.code!='nonrepresentable':raise
                # Host previews favor speed (zlib level 1). Retry bounded
                # stronger compression before rejecting a representable edit.
                # Keep the source's native ancillary chunks via merge_idat.
                optimized=_compress_png(rendered,6,self.check)
                try:
                    result=fit_prefix(merge_idat(initial[1],optimized,self.check),len(initial[1]),self.check)
                except GameAssetError as stronger_error:
                    if stronger_error.code!='nonrepresentable':raise
                    optimized=_compress_png(rendered,9,self.check)
                    try:
                        result=fit_prefix(merge_idat(initial[1],optimized,self.check),len(initial[1]),self.check)
                    except GameAssetError as strongest_error:
                        if strongest_error.code!='nonrepresentable':raise
                        optimized=_zero_filter_png(rendered,self.check)
                        result=fit_prefix(merge_idat(initial[1],optimized,self.check),len(initial[1]),self.check)
        else:png_info(result,self.check)
        # The standard decoder proves that the internal ancillary structure did
        # not alter the intended target pixels or any unselected spatial view.
        checked=codec.decode(result,{'format':'png'})
        require(tuple(frame.frame_id for frame in checked.frames)==tuple(row[0] for row in initial[2]))
        for frame,old in zip(checked.frames,initial[2]):
            self.check()
            wanted=targets.get(old[0],old[1])
            require(decode_png_rgba(frame.png)==decode_png_rgba(wanted),'contract','Fixed PNG prefix changed requested view pixels')
        del checked
        self.check();require(document_facts(document,self.codec_id)==initial,'contract','Original image snapshot changed at closure')
        return result
