# SPDX-License-Identifier: GPL-3.0-only
"""Edit individual transparent GIF source rectangles, preserving the original global palette."""
from collections.abc import Mapping
from io import BytesIO
from struct import pack, unpack_from

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

CID = 'vn_slay_gif:rectangles'
CONFIG = {'variant':'slay-gif89a-global256-rectangles-v1'}
CANVASES = {(1768,1200,10),(2100,1200,9),(2100,1200,6),(1674,1200,5)}
MAX = 32*1024**2


def check(ok):
    if not ok:
        raise GameAssetError('variant','Expected Slay GIF with original geometry, global palette, transparent index and keep disposal')


def structure(raw):
    check(type(raw) is bytes and 800<len(raw)<=MAX and raw[:6]==b'GIF89a' and raw[10:13]==b'\xf7\xff\0')
    width,height=unpack_from('<HH',raw,6)
    pos=781
    records=[]
    for ext in (b'NETSCAPE2.0',b'XMP DataXMP'):
        check(raw[pos:pos+14]==b'!\xff\x0b'+ext)
        pos+=14
        limit=min(len(raw),pos+65536)
        while pos<limit and raw[pos]:
            pos+=1+raw[pos]
        check(pos<limit)
        pos+=1
    while pos<len(raw) and raw[pos]==33:
        check(len(records)<10 and raw[pos:pos+4]==b'!\xf9\x04\x05'
              and raw[pos+6:pos+9]==b'\xff\0,' and raw[pos+17:pos+19]==b'\0\x08')
        x,y,w,h=unpack_from('<HHHH',raw,pos+9)
        check(0<w<=width-x and 0<h<=height-y)
        start=pos+18
        pos=start+1
        while pos<len(raw) and raw[pos]:
            pos+=1+raw[pos]
        check(pos<len(raw) and pos>start+1)
        pos+=1
        records.append((start,pos,w,h))
    check((width,height,len(records)) in CANVASES and raw[pos:]==b';')
    return tuple(records)


def isolated(raw,record):
    start,end,w,h=record
    wh=pack('<HH',w,h)
    return raw[:6]+wh+raw[10:781]+raw[start-18:start-10]+b',\0\0\0\0'+wh+b'\0'+raw[start:end]+b';'


class Rectangles:
    codec_id=CID
    version='1.0.0'
    api_version=1
    can_write=True
    parallel_decode=False

    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CONFIG)

    def decode(self,raw,config):
        self.validate_config(config)
        records=structure(raw)
        frames=[]
        for i,rec in enumerate(records):
            start,end,w,h=rec
            with Image.open(BytesIO(isolated(raw,rec))) as view:
                check(view.mode=='P' and view.size==(w,h) and view.info.get('transparency')==255)
                rgba=view.convert('RGBA').tobytes()
                frames.append(ImageFrame(f'rect-{i:02d}',encode_rgba_png(w,h,rgba),w,h))
        return ImageDocument(CID,raw,tuple(frames),records)

    def encode(self,document,replacements,config):
        check(type(document) is ImageDocument and isinstance(replacements,Mapping))
        base=self.decode(document.raw,config)
        check(base==document and set(replacements)<={f.frame_id for f in base.frames})
        raw=base.raw
        palette=raw[13:781]
        colors={tuple(palette[3*i:3*i+3])+(255,):i for i in range(255)}
        result=bytearray()
        last=0
        for frame,(start,end,w,h) in zip(base.frames,base.state,strict=True):
            if frame.frame_id not in replacements:
                continue
            png=replacements[frame.frame_id]
            check(type(png) is bytes and len(png)<=MAX)
            if png==frame.png:
                continue
            rw,rh,rgba=decode_png_rgba(png)
            check((rw,rh)==(w,h))
            try:
                indexes=bytes(colors[p] if p[3] else 255 for p in zip(*[rgba[i::4] for i in range(4)]))
            except KeyError as exc:
                raise GameAssetError('palette','Use original GIF palette colors and binary transparency') from exc
            stream=BytesIO()
            with Image.frombytes('P',(w,h),indexes) as layer:
                layer.putpalette(palette)
                layer.save(stream,format='GIF',optimize=False,interlace=False)
            fresh=stream.getvalue()
            check(fresh[13:781]==palette and fresh[781:786]==b',\0\0\0\0'
                  and fresh[790:792]==b'\0\x08' and fresh[-2:]==b'\0;')
            result+=raw[last:start]+fresh[791:-1]
            last=end
            check(len(result)<=MAX)
        result+=raw[last:]
        rebuilt=bytes(result)
        actual=self.decode(rebuilt,config)
        for old,new in zip(base.frames,actual.frames,strict=True):
            if old.frame_id not in replacements:
                check(old==new)
            else:
                expected=decode_png_rgba(replacements[old.frame_id])[2]
                observed=decode_png_rgba(new.png)[2]
                check(expected[3::4]==observed[3::4])
                if expected!=observed:
                    check(all(a==b or not a[3] for a,b in zip(zip(*[expected[i::4] for i in range(4)]),zip(*[observed[i::4] for i in range(4)]))))
        return rebuilt


def setup(context):
    context.register_image_codec(Rectangles())

