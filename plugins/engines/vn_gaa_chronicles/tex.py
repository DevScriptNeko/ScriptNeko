# SPDX-License-Identifier: GPL-3.0-only
"""MT Framework PC A3. Expose storage channels, not a game shader simulation."""
from collections.abc import Mapping
from hashlib import sha256
import struct
from scriptneko.sdk import (GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png,
                            decode_bc1_rgba,encode_bc1_indices)
from . import bc7


def need(ok):
    if not ok:
        raise GameAssetError('variant','Unexpected TEX surface, extent or replacement')


def layout(raw):
    need(type(raw) is bytes and 24<=len(raw)<=64*1024**2 and raw[:8]==bytes.fromhex('54455800a3900020'))
    header,count,tag,kind=struct.unpack_from('<IBBH',raw,8)
    width,height,levels=header>>6&8191,header>>19,header&63
    need(count==1 and kind==1 and tag in (7,19,25,42,54) and 1<=levels<=14)
    need(width and height and width*height<=16777216 and len(raw)>=16+8*levels)
    offsets=struct.unpack_from('<'+'Q'*levels,raw,16)+(len(raw),)
    need(offsets[0]==16+8*levels)
    frames=[]
    for i in range(levels):
        w,h=max(1,width>>i),max(1,height>>i)
        n=w*h*4 if tag==7 else ((w+3)//4)*((h+3)//4)*(8 if tag in (19,25) else 16)
        start,end=offsets[i:i+2]
        need(end-start==n)
        rows=max(1,8300000//w)
        rows=h if w*h<=16000000 else (rows//4)*4
        for y in range(0,h,rows):
            frames.append((f'mip-{i:02d}-y{y}',start,end,w,h,y,min(h-y,rows)))
    return tag,frames


def decode_pixels(tag,raw,w,h):
    if tag==7:
        return raw
    if tag in (19,25):
        return decode_bc1_rgba(raw,w,h)
    return bc7.decode(raw,w,h)


class Texture:
    api_version=1
    version='1.0.0'
    codec_id='vn_gaa_chronicles:tex'
    can_write=True

    def validate_config(self,c):
        need(isinstance(c,Mapping) and not c)

    def decode(self,raw,c):
        self.validate_config(c)
        tag,layout_rows=layout(raw)
        frames=[]
        previous=None
        for key,start,end,w,h,y,rows in layout_rows:
            if previous!=start:
                rgba=decode_pixels(tag,raw[start:end],w,h)
                previous=start
            png=encode_rgba_png(w,rows,rgba[y*w*4:(y+rows)*w*4])
            frames.append(ImageFrame(key,png,w,rows))
        return ImageDocument(self.codec_id,raw,tuple(frames),sha256(raw).digest())

    def encode(self,doc,replacements,c):
        need(type(doc) is ImageDocument and isinstance(replacements,Mapping))
        base=self.decode(doc.raw,c)
        need(base==doc and base.state==doc.state and set(replacements)<={frame.frame_id for frame in base.frames})
        if not replacements:
            return doc.raw
        tag,layout_rows=layout(doc.raw)
        edits={}
        for key,start,end,w,h,y,rows in layout_rows:
            if key not in replacements:
                continue
            width,height,pixels=decode_png_rgba(replacements[key])
            need((width,height)==(w,rows))
            if start not in edits:
                edits[start]=(end,w,h,bytearray(decode_pixels(tag,doc.raw[start:end],w,h)))
            edits[start][3][y*w*4:(y+rows)*w*4]=pixels
        result=bytearray(doc.raw)
        for start,(end,w,h,pixels) in edits.items():
            raw=doc.raw[start:end]
            pixels=bytes(pixels)
            if tag==7:
                result[start:end]=pixels
            elif tag in (19,25):
                result[start:end]=encode_bc1_indices(raw,w,h,pixels)
            else:
                result[start:end]=bc7.encode(raw,w,h,pixels,lambda:None)
            need(decode_pixels(tag,bytes(result[start:end]),w,h)==pixels)
        return bytes(result)
