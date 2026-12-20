# SPDX-License-Identifier: GPL-3.0-only
"""Static Hundred Line MDB1 and native packed DDS support. No game runtime."""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from struct import unpack_from,pack,pack_into
import math
import os
import lz4.block
from PIL import Image
from scriptneko.sdk import (ArchiveIndex,ArchiveMember,GameAssetError,ImageDocument,ImageFrame,
    decode_bc1_rgba,encode_bc1_indices,decode_bc3_rgba,encode_bc3_palette_indices,
    decode_png_rgba,encode_rgba_png)
from plugins.vn_unity_container import bc7
from plugins.vn_unity_container.snapshot import same
if __package__:
    from .pins import PINS
else:
    from pins import PINS
MIB=1024**2
KIND='vn_hundred_art:'
IMAGE={'variant':'thl-dx11-dds-v1'}

def need(ok):
    if not ok: raise GameAssetError('layout','Unexpected Hundred Line archive, texture or edit')

def size(stream):
    stream.seek(0,2)
    return stream.tell()

def read(stream,p,n):
    need(0<=n<=64*MIB and 0<=p<=size(stream)-n)
    stream.seek(p)
    raw=b''.join(stream.read(min(n-i,65536)) for i in range(0,n,65536))
    need(len(raw)==n)
    return raw

def emit(output,data):
    for i in range(0,len(data),65536):
        part=data[i:i+65536]
        need(output.write(part)==len(part))

def copy(src,at,length,dst):
    src.seek(at)
    while length:
        n=min(length,65536)
        block=src.read(n)
        need(len(block)==n and dst.write(block)==n)
        length-=n

def distinct(a,b):
    if a is b:return False
    try:return not os.path.samestat(os.fstat(a.fileno()),os.fstat(b.fileno()))
    except (AttributeError,OSError,ValueError,TypeError):return True

def unwrap(raw):
    need(type(raw)==bytes and 8<len(raw)<=64*MIB)
    expected,stored=unpack_from('<II',raw)
    need(128<=expected<=40*MIB and len(raw)==8+stored and 0<stored<=expected)
    if expected==stored:return raw[8:]
    try:
        data=lz4.block.decompress(raw[8:],uncompressed_size=expected)
    except (ValueError,lz4.block.LZ4BlockError) as error:
        raise GameAssetError('compression','Invalid LZ4 DDS block') from error
    need(len(data)==expected)
    return data

def wrap(data,plain):
    encoded=data if plain else lz4.block.compress(data,store_size=False)
    if len(encoded)>=len(data):encoded=data
    wrapped=pack('<II',len(data),len(encoded))+encoded
    need(unwrap(wrapped)==data)
    return wrapped

class Archive:
    api_version=1
    version='1.0.0'
    batch_read_api_version=1
    can_write=True
    codec_id=KIND+'mdb1'

    def validate_config(self,config):
        need(isinstance(config,Mapping) and set(config)=={'archive'} and
             type(config['archive'])==str and config['archive'] in PINS)

    def inspect(self,src,config):
        self.validate_config(config)
        magic,n,slots,total,start,extent=unpack_from('<4sIIIQQ',read(src,0,32))
        need(magic==b'MDB1' and n==slots==total+1 and 2<=n<=66000 and
             start==8+168*n and start<extent==size(src)<=8*1024*MIB)
        head=read(src,0,start)
        labels=32+n*16
        entries=labels+128*n
        need(sha256(head[:24]+head[32:entries]).hexdigest()==PINS[config['archive']])
        names=[None]*total
        for i in range(1,n):
            idx=unpack_from('<I',head,32+i*16+4)[0]
            need(idx<total and names[idx] is None)
            names[idx]=head[labels+i*128:labels+i*128+128].partition(b'\0')[0]
        members=[]
        cursor=0
        for i,name in enumerate(names):
            p=entries+i*24
            rel,z,w=unpack_from('<QQQ',head,p)
            need(cursor==rel and start+rel+w<=extent and 0<w<=z<=64*MIB)
            cursor+=w
            if not name.startswith(b'img '):continue
            path=name[4:].decode('ascii').replace('\\','/')
            need(path.startswith('images/') and z<=40*MIB)
            members.append(ArchiveMember(f'dds-{i:05d}',path+'.dds',8+w,(start+rel,z,w,p)))
        need(start+cursor==extent and members)
        return ArchiveIndex(self.codec_id,tuple(members),(sha256(head).digest(),start,entries,total))

    def capture(self,src,index,config):
        fresh=self.inspect(src,config)
        need(type(index) is ArchiveIndex and same(fresh,index))
        return fresh

    def read_member(self,src,index,key,output,config):
        @contextmanager
        def single(_):
            yield output
        self.read_members(src,index,(key,),single,config)

    def read_members(self,src,index,keys,open_output,config):
        fresh=self.capture(src,index,config)
        need(type(keys)==tuple and len(keys)==len(set(keys)))
        for key in keys:
            m=fresh.member(key)
            a,z,w,_=m.state
            with open_output(key) as output:
                need(distinct(src,output))
                emit(output,pack('<II',z,w))
                copy(src,a,w,output)

    def rebuild(self,src,index,replacements,out,config):
        fresh=self.capture(src,index,config)
        need(distinct(src,out) and isinstance(replacements,Mapping))
        changed={}
        for key,body in replacements.items():
            a,z,w,p=fresh.member(key).state
            need(distinct(out,body) and distinct(src,body))
            new=read(body,0,size(body))
            before=unwrap(pack('<II',z,w)+read(src,a,w))
            after=unwrap(new)
            limit=148 if before[84:88]==b'DX10' else 128
            need(after[:limit]==before[:limit] and len(after)==len(before))
            layout(after)
            changed[p]=(body,len(new)-8)
        if not changed:
            copy(src,0,size(src),out)
            return
        _,start,entries,total=fresh.state
        head=bytearray(read(src,0,start))
        end=begin=start
        parts=[]
        for i in range(total):
            p=entries+i*24
            rel,z,w=unpack_from('<QQQ',head,p)
            n=w
            if p in changed:
                body,n=changed[p]
                parts.extend(((src,begin,rel+start-begin),(body,8,n)))
                begin=start+rel+w
            pack_into('<QQQ',head,p,end-start,z,n)
            end+=n
        need(end<=8*1024*MIB)
        pack_into('<Q',head,24,end)
        parts.append((src,begin,size(src)-begin))
        emit(out,head)
        for obj,offset,n in parts:copy(obj,offset,n,out)

def layout(x):
    need(128<=len(x)<=40*MIB and x[:4]==b'DDS ' and unpack_from('<I',x,4)[0]==124)
    h,w,_,dep,levels=unpack_from('<5I',x,12)
    levels=max(levels,1)
    need(1<=w<=4096 and 1<=h<=4096 and levels<=max(w,h).bit_length() and dep<=128)
    caps=unpack_from('<I',x,112)[0]
    need(caps in (0,0xfe00,0x200000))
    faces=6 if caps==0xfe00 else 1
    slices=max(dep,1)
    need((slices==1 and not caps==0x200000) or (slices>1 and caps==0x200000 and levels==1))
    four=x[84:88]
    at=128
    if four==b'DX10':
        code,dim,flags,array,alpha=unpack_from('<5I',x,128)
        need(dim==3 and array==1 and flags in (0,4))
        fam={71:'bc1',72:'bc1',77:'bc3',78:'bc3',98:'bc7',99:'bc7'}.get(code)
        at=148
    elif four==bytes(4):
        fam={(16,31744,992,31,32768):'argb1555',(32,16711680,65280,255,0):'bgrx',
             (8,0,0,0,255):'a8'}.get(unpack_from('<5I',x,88))
    else:fam={b'DXT1':'bc1',b'DXT5':'bc3',b'q\0\0\0':'half'}.get(four)
    need(fam is not None)
    views=[]
    pixels=0
    for layer in range(faces*slices):
        for level in range(levels):
            width,height=max(1,w>>level),max(1,h>>level)
            pixels+=width*height
            if fam.startswith('bc'):n=((width+3)//4)*((height+3)//4)*(8 if fam=='bc1' else 16)
            else:n=width*height*{'half':8,'argb1555':2,'bgrx':4,'a8':1}[fam]
            views.append((layer,level,width,height,at,n))
            at+=n
    # Two square BC1 resources have 24 stored trailing bytes outside the declared mip chain.
    extra=len(x)-at
    need(extra==0 or (extra==24 and fam=='bc1' and w==h and (w,levels) in ((64,7),(256,9))))
    need(pixels<=40*MIB)
    return fam,views

def pixels(family,data,w,h):
    if family=='bc1':return decode_bc1_rgba(data,w,h)
    if family=='bc3':return decode_bc3_rgba(data,w,h)
    if family=='bc7':return bc7.decode(data,w,h)
    if family=='a8':
        image=Image.new('RGBA',(w,h),'white')
        image.putalpha(Image.frombytes('L',(w,h),data))
        return image.tobytes()
    if family=='bgrx':
        return Image.frombytes('RGB',(w,h),data,'raw','BGRX').convert('RGBA').tobytes()
    if family=='argb1555':
        out=bytearray()
        for i in range(0,len(data),2):
            n=unpack_from('<H',data,i)[0]
            vals=[(n>>s)&31 for s in (10,5,0)]
            out.extend((v<<3)|(v>>2) for v in vals)
            out.append(255 if n&32768 else 0)
        return bytes(out)
    need(family=='half')
    # FP16 volume previews are normalized. Unchanged channels keep exact stored bits.
    out=bytearray()
    for i in range(0,len(data),2):
        v=unpack_from('<e',data,i)[0]
        out.append(0 if math.isnan(v) or v<=0 else (255 if v>=1 else round(v*255)))
    return bytes(out)

def native(family,data,w,h,target,check):
    if family=='bc1':return encode_bc1_indices(data,w,h,target)
    if family=='bc3':return encode_bc3_palette_indices(data,w,h,target)
    if family=='bc7':return bc7.encode(data,w,h,target,check)
    out=bytearray(data)
    if family=='a8':
        need(all(target[i::4]==b'\xff'*(w*h) for i in range(3)))
        out[:]=target[3::4]
    elif family=='bgrx':
        need(target[3::4]==b'\xff'*(w*h))
        out[0::4]=target[2::4]
        out[1::4]=target[1::4]
        out[2::4]=target[0::4]
    elif family=='half':
        before=pixels(family,data,w,h)
        for i,v in enumerate(target):
            if v!=before[i]:pack_into('<e',out,2*i,v/255)
    else:
        need(family=='argb1555')
        for i in range(0,len(target),4):
            r,g,b,a=target[i:i+4]
            n=((a>>7)<<15)|((r>>3)<<10)|((g>>3)<<5)|(b>>3)
            pack_into('<H',out,i//2,n)
    return bytes(out)

def boxes(layer,level,w,h):
    stride=2048
    for y in range(0,h,stride):
        for x in range(0,w,stride):
            yield f'layer-{layer:03d}-mip-{level:02d}-{x}-{y}',(x,y,min(w,x+stride),min(h,y+stride))

class Dds:
    api_version=1
    version='1.0.0'
    codec_id=KIND+'dds'
    can_write=True
    parallel_decode=True

    def __init__(self,cancellation=None):self.cancellation=cancellation
    def check(self):
        if self.cancellation is not None:self.cancellation.check()
    def validate_config(self,config):
        need(isinstance(config,Mapping) and dict(config)==IMAGE)

    def decode(self,raw,config):
        self.validate_config(config)
        data=unwrap(raw)
        family,views=layout(data)
        frames=[]
        for layer,level,w,h,at,n in views:
            self.check()
            rgb=pixels(family,data[at:at+n],w,h)
            with Image.frombytes('RGBA',(w,h),rgb) as img:
                for key,box in boxes(layer,level,w,h):
                    with img.crop(box) as part:
                        png=encode_rgba_png(*part.size,part.tobytes())
                        frames.append(ImageFrame(key,png,*part.size))
        return ImageDocument(self.codec_id,raw,tuple(frames),family)

    def encode(self,doc,replacements,config):
        self.validate_config(config)
        need(type(doc)==ImageDocument and isinstance(replacements,Mapping) and same(self.decode(doc.raw,config),doc))
        data=unwrap(doc.raw)
        family,views=layout(data)
        result=bytearray(data)
        edits=dict(replacements)
        for layer,level,w,h,at,n in views:
            self.check()
            parts=[(k,box) for k,box in boxes(layer,level,w,h) if k in edits]
            if not parts:continue
            base=data[at:at+n]
            before=pixels(family,base,w,h)
            with Image.frombytes('RGBA',(w,h),before) as dest:
                for k,box in parts:
                    a,b,raw=decode_png_rgba(edits.pop(k))
                    need((a,b)==(box[2]-box[0],box[3]-box[1]))
                    with Image.frombytes('RGBA',(a,b),raw) as img:dest.paste(img,box[:2])
                new=dest.tobytes()
            if new==before:continue
            payload=native(family,base,w,h,new,self.check)
            need(len(payload)==n and pixels(family,payload,w,h)==new)
            result[at:at+n]=payload
        need(not edits)
        if result==data:return doc.raw
        return wrap(bytes(result),len(doc.raw)==len(data)+8)

def setup(context):
    context.register_archive_codec(Archive())
    context.register_image_codec(Dds())
