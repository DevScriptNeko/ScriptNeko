# SPDX-License-Identifier: GPL-3.0-only
"""Read physically pinned Unity resS extents with fixed-size edits only."""
from pathlib import Path
from collections.abc import Mapping
from functools import lru_cache
import os,json
from hashlib import sha256
from PIL import Image
from scriptneko.sdk import (ImageDocument,ImageFrame,ArchiveIndex,ArchiveMember,GameAssetError,
   decode_bc1_rgba,encode_bc1_indices,decode_bc3_rgba,encode_bc3_palette_indices,
   decode_png_rgba,encode_rgba_png)

OWNER='vn_verified_ress'
def check(ok):
    if not ok:raise GameAssetError('variant','Unexpected sidecar, pixel layout, or replacement')
@lru_cache(maxsize=1)
def tables():
    raw=Path(__file__).with_name('layout.json').read_bytes()
    check(sha256(raw).hexdigest()=='10b7fa9463d4b74818abe7adcf735b336b07e95bb370a25258e7737dc9cdc3aa')
    return json.loads(raw)
def table(config):
    check(isinstance(config,Mapping) and set(config)=={'layout'} and type(config['layout']) is str and config['layout'] in tables())
    size,rows=tables()[config['layout']]
    return size,rows
def distinct(a,b):
    if a is b:return False
    try:return not os.path.samestat(os.fstat(a.fileno()),os.fstat(b.fileno()))
    except (OSError,ValueError,AttributeError):return True
def size(f):
    pos=f.tell();f.seek(0,2);length=f.tell();f.seek(pos);return length
def copy(f,offset,n,out):
    f.seek(offset)
    while n:
        step=min(n,1024**2)
        block=f.read(step);check(len(block)==step and out.write(block)==step)
        n-=step
class Side:
    codec_id=OWNER+':bank'
    api_version=1
    version='1.0.0'
    batch_read_api_version=1
    can_write=True
    @staticmethod
    def validate_config(c):table(c)
    def inspect(self,stream,c):
        length,rows=table(c)
        check(size(stream)==length)
        return ArchiveIndex(self.codec_id,tuple(ArchiveMember(f'p{i}',f'g{w}-{h}-{levels}-{fmt}-p{i}.tex',n,start)
            for start,i,n,w,h,levels,fmt in rows),length)
    def verified(self,stream,index,c):
        fresh=self.inspect(stream,c)
        check(type(index) is ArchiveIndex and index==fresh and index.state==fresh.state and all(
            a.state==b.state for a,b in zip(index.members,fresh.members,strict=True)))
        return fresh
    def read_member(self,stream,index,key,out,c):
        m=self.verified(stream,index,c).member(key)
        check(distinct(stream,out))
        copy(stream,m.state,m.size,out)
    def read_members(self,stream,index,keys,open_output,c):
        items=self.verified(stream,index,c)
        check(type(keys) is tuple and len(keys)<=len(items.members) and len(keys)==len(set(keys)))
        for key in keys:
            m=items.member(key)
            with open_output(key) as out:
                check(distinct(stream,out));copy(stream,m.state,m.size,out)
    def rebuild(self,stream,index,replacements,out,c):
        fresh=self.verified(stream,index,c)
        check(isinstance(replacements,Mapping) and distinct(stream,out) and not size(out))
        fixed=dict(replacements)
        check(set(fixed)<={m.key for m in fresh.members})
        at=0
        for m in fresh.members:
            if m.key not in fixed:continue
            f=fixed[m.key]
            check(size(f)==m.size and distinct(f,stream) and distinct(f,out))
            copy(stream,at,m.state-at,out)
            copy(f,0,m.size,out)
            at=m.state+m.size
        copy(stream,at,fresh.state-at,out)
        check(size(out)==fresh.state)
def entry(c):
    check(isinstance(c,Mapping) and set(c)=={'layout','path'} and type(c['path']) is int)
    size,rows=table({'layout':c['layout']})
    for row in rows:
        if row[1]==c['path']:return row
    check(False)
def pixels(data,w,h,fmt):
    if fmt in (10,12):
        return Image.frombytes('RGBA',(w,h),(decode_bc1_rgba if fmt==10 else decode_bc3_rgba)(data,w,h))
    if fmt==1:
        image=Image.new('RGBA',(w,h),'white')
        image.putalpha(Image.frombytes('L',(w,h),data))
        return image
    return Image.frombytes('RGB' if fmt==3 else 'RGBA',(w,h),data).convert('RGBA')
def encode(image,data,w,h,fmt):
    if fmt in (10,12):return (encode_bc1_indices if fmt==10 else encode_bc3_palette_indices)(data,w,h,image.tobytes())
    if fmt==1:
        check(image.getextrema()[:3]==((255,255),)*3)
        return image.getchannel('A').tobytes()
    if fmt==3:check(image.getextrema()[3]==(255,255))
    return image.convert('RGB' if fmt==3 else 'RGBA').tobytes()
def levels(c):
    _,_,total,w,h,count,fmt=entry(c)
    start=0
    for level in range(count):
        n=((w+3)//4)*((h+3)//4)*(8 if fmt==10 else 16) if fmt in (10,12) else w*h*fmt
        yield level,start,start+n,w,h,fmt
        start+=n
        w,h=max(w//2,1),max(h//2,1)
    check(start==total)
def tiles(level,w,h):
    for y in range(0,h,2048):
        for x in range(0,w,2048):
            yield f'mip-{level:02d}-{x}-{y}',(x,y,min(x+2048,w),min(y+2048,h))
class Texture:
    can_write=True
    codec_id=OWNER+':texture'
    version='1.0.0'
    api_version=1
    @staticmethod
    def validate_config(c):entry(c)
    def decode(self,raw,c):
        check(type(raw) is bytes and len(raw)==entry(c)[2])
        frames=[]
        for level,start,end,w,h,fmt in levels(c):
            image=pixels(raw[start:end],w,h,fmt).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            for key,box in tiles(level,w,h):
                tile=image.crop(box)
                frames.append(ImageFrame(key,encode_rgba_png(*tile.size,tile.tobytes()),*tile.size))
        return ImageDocument(self.codec_id,raw,tuple(frames))
    def encode(self,document,replacements,c):
        check(type(document) is ImageDocument and isinstance(replacements,Mapping))
        base=self.decode(document.raw,c)
        edits=dict(replacements)
        check(document==base and set(edits)<={f.frame_id for f in base.frames})
        out=bytearray(base.raw)
        for level,start,end,w,h,fmt in levels(c):
            changed=[(key,box) for key,box in tiles(level,w,h) if key in edits]
            if not changed:continue
            data=base.raw[start:end]
            image=pixels(data,w,h,fmt).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            for key,(x,y,r,b) in changed:
                a,z,raw=decode_png_rgba(edits[key])
                check((a,z)==(r-x,b-y))
                image.paste(Image.frombytes('RGBA',(a,z),raw),(x,y))
            flipped=image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            replacement=encode(flipped,data,w,h,fmt)
            check(len(replacement)==len(data) and pixels(replacement,w,h,fmt).tobytes()==flipped.tobytes())
            out[start:end]=replacement
        return bytes(out)
def setup(context):
    context.register_archive_codec(Side())
    context.register_image_codec(Texture())

