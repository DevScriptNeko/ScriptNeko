# SPDX-License-Identifier: GPL-3.0-only
"""Misericorde original GIF image rectangles, local/global palettes and timing."""
from collections.abc import Mapping
from io import BytesIO
from struct import unpack_from, pack
from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

CONFIG={'variant':'misericorde-gif-rectangles-v1'}
CID='vn_renpy_fresh:gif'
MAX=32*1024**2


def check(ok):
    if not ok:
        raise GameAssetError('variant','Expected a qualified GIF89a rectangle and its original palette')


def structure(raw):
    check(type(raw) is bytes and 20<=len(raw)<=MAX and raw[:6]==b'GIF89a')
    width,height=unpack_from('<HH',raw,6)
    check(0<width<=17952 and 0<height<=3648 and width*height<=20_000_000)
    def palette(start,flags):
        size=3*(2<<(flags&7)) if flags&128 else 0
        check(start+size<len(raw))
        return raw[start:start+size]
    def skip(pos):
        while pos<len(raw) and raw[pos]:
            pos+=1+raw[pos]
        check(pos<len(raw))
        return pos+1
    global_table=palette(13,raw[10])
    pos=13+len(global_table)
    frames=[];alpha=None;area=0
    while pos<len(raw) and raw[pos]!=59:
        check(pos+3<len(raw))
        if raw[pos]==33:
            tag=raw[pos+1]
            check(tag in (249,255))
            if tag==249:
                check(pos+8<=len(raw) and raw[pos+2]==4 and raw[pos+7]==0)
                alpha=raw[pos+6] if raw[pos+3]&1 else None
            pos=skip(pos+2)
            continue
        check(raw[pos]==44 and pos+10<len(raw) and len(frames)<12)
        x,y,w,h,flags=unpack_from('<HHHHB',raw,pos+1)
        check(flags&120==0 and w and h and x+w<=width and y+h<=height)
        area+=w*h
        check(area<=32_000_000)
        pos+=10
        local=palette(pos,flags)
        pos+=len(local)
        pal=local or global_table
        check(pal and (alpha is None or alpha<len(pal)//3))
        check(pos+1<len(raw) and 2<=raw[pos]<=8 and raw[pos+1]!=0)
        end=skip(pos+1)
        frames.append((w,h,pal,alpha,pos,end))
        pos=end;alpha=None
    check(frames and raw[pos:]==b';')
    return tuple(frames)


def colors(table,alpha):
    return [table[i:i+3]+bytes((0 if i//3==alpha else 255,)) for i in range(0,len(table),3)]


def rectangle(raw,record):
    w,h,table,alpha,start,end=record
    wh=pack('<HH',w,h)
    flags=128+((len(table)//3).bit_length()-2)
    single=(b'GIF89a'+wh+bytes((flags,0,0))+table+b',\0\0\0\0'+wh+b'\0'+raw[start:end]+b';')
    try:
        with Image.open(BytesIO(single)) as src:
            check(src.mode in ('P','L') and src.size==(w,h))
            indices=src.tobytes()
    except (ValueError,OSError,SyntaxError,IndexError) as exc:
        raise GameAssetError('gif','Invalid GIF image data') from exc
    check(max(indices)<len(table)//3)
    rgba=bytearray(w*h*4)
    for k in range(3):
        rgba[k::4]=indices.translate(table[k::3].ljust(256,b'\0'))
    rgba[3::4]=indices.translate(bytes(0 if i==alpha else 255 for i in range(256)))
    return Image.frombytes('RGBA',(w,h),bytes(rgba))


def tiles(index,w,h):
    step=2048 if w>8192 or w*h>8_300_000 else w
    for x in range(0,w,step):
        yield 'rect-%02d-x%05d'%(index,x),(x,0,min(w,x+step),h)


def compressed(view,table,alpha):
    lookup={color:i for i,color in enumerate(colors(table,alpha))}
    px=view.tobytes()
    try:
        indices=bytes(alpha if not px[p+3] and alpha is not None else lookup[px[p:p+4]] for p in range(0,len(px),4))
    except KeyError as exc:
        raise GameAssetError('palette','Use existing GIF palette colors and binary transparency') from exc
    stream=BytesIO()
    with Image.frombytes('P',view.size,indices) as frame:
        frame.putpalette(table)
        frame.save(stream,format='GIF',optimize=False,interlace=False)
    result=stream.getvalue()
    record,=structure(b'GIF89a'+result[6:])
    check(record[2].startswith(table))
    return result[record[4]:record[5]]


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
            with rectangle(raw,rec) as src:
                for key,box in tiles(i,*src.size):
                    with src.crop(box) as part:
                        png=encode_rgba_png(part.width,part.height,part.tobytes())
                        frames.append(ImageFrame(key,png,part.width,part.height))
        return ImageDocument(CID,raw,tuple(frames),records)

    def encode(self,document,replacements,config):
        check(type(document) is ImageDocument and isinstance(replacements,Mapping))
        base=self.decode(document.raw,config)
        changes=dict(replacements)
        original={f.frame_id:f.png for f in base.frames}
        check(document==base and changes.keys()<=original.keys())
        out=bytearray()
        last=0
        for i,rec in enumerate(base.state):
            w,h,table,alpha,start,end=rec
            updates=[(key,box) for key,box in tiles(i,w,h) if key in changes and changes[key]!=original[key]]
            if not updates:
                continue
            with rectangle(base.raw,rec) as src:
                for key,box in updates:
                    tw,th,rgba=decode_png_rgba(changes[key])
                    check((tw,th)==(box[2]-box[0],h))
                    with Image.frombytes('RGBA',(tw,th),rgba) as part:src.paste(part,box)
                packed=compressed(src,table,alpha)
                with rectangle(packed,(w,h,table,alpha,0,len(packed))) as verified:
                    check(verified.getchannel('A').tobytes()==src.getchannel('A').tobytes())
                    check(verified.convert('RGBa').tobytes()==src.convert('RGBa').tobytes())
            out+=base.raw[last:start]+packed
            check(len(out)<=MAX)
            last=end
        out+=base.raw[last:]
        result=bytes(out)
        structure(result)
        return result


def sample(raw):
    first=structure(raw)[0]
    doc=Rectangles().decode(raw,CONFIG)
    w,h,data=decode_png_rgba(doc.frames[0].png)
    color=next(c for c in colors(first[2],first[3]) if c[3] and c!=data[:4])
    return encode_rgba_png(w,h,color+data[4:])
