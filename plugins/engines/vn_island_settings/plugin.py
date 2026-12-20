# SPDX-License-Identifier: GPL-3.0-only
"""Standalone settings and icon only. Never opens a KIF container or executable."""
from collections.abc import Mapping
from hashlib import sha256
import re
import struct
from scriptneko.sdk import (
    Document,Unit,FormatError,ImageDocument,ImageFrame,GameAssetError,
    SingleFileArchiveCodec,encode_rgba_png,decode_png_rgba,
)

SCOPE={'variant':'island-3508164-settings-v1'}
TEXT_PIN='d79864181b2ff03858fd42bf1d2d8e1baf79a8047a4ff0baf0325e117c7deb41'
ICON_PIN='1d72420fd97f4e14fc65d8d18a4bdada019ac99cec25a08008c46d55cce7b241'
LABEL=re.compile(r'\$([0-9]{4})-[0-9]{4}\$')
SYMBOL=re.compile(r'%s|%|&|info\.txt|\*\.txt|[\\@$#^]')

def fail():
    raise FormatError('settings','Unexpected ISLAND label structure, token order or value')

def signature(s):
    if (type(s) is not str or not s.strip() or not s.isprintable()
            or len(s.encode('utf-8'))>192 or s.lstrip().startswith(('/','$'))
            or re.search(r'%(?!s)|&(?![^\s&])',s)):
        fail()
    return tuple(SYMBOL.findall(s))

def labels(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=192*1024:
        fail()
    try:
        lines=raw.decode('utf-8').split('\r\n')
    except UnicodeError:
        fail()
    if len(lines)!=3766 or lines[-1]!='':
        fail()
    shape=lines.copy()
    fields={}
    for i,record in enumerate(lines[:-1]):
        match=LABEL.fullmatch(record)
        if match and 11<=int(match[1])<=520 and lines[i+1]!='$nr$':
            key=record[1:-1]
            if key in fields:fail()
            shape[i+1]='\x00'+'\x01'.join(signature(lines[i+1]))
            fields[key]=i+1
    if len(fields)!=292:fail()
    return lines,fields,sha256('\r\n'.join(shape).encode()).hexdigest()

class Settings:
    format_id='vn_island_settings:menu'
    api_version=1
    version='1.0.0'
    def validate_config(self,config):
        if config!=SCOPE:fail()
    def parse(self,raw,config):
        self.validate_config(config)
        lines,fields,pin=labels(raw)
        if pin!=TEXT_PIN:fail()
        rows=tuple(Unit(k,lines[i],order=i) for k,i in fields.items())
        return Document(self.format_id,raw,rows,pin)
    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):fail()
        fresh=self.parse(document.raw,config)
        if fresh!=document or fresh.state!=document.state:fail()
        lines,fields,_=labels(document.raw)
        if len(translations)>len(fields):fail()
        for key,text in translations.items():
            if key not in fields or signature(text)!=signature(lines[fields[key]]):fail()
            lines[fields[key]]=text
        result='\r\n'.join(lines).encode()
        check=self.parse(result,config)
        if tuple((x.key,translations.get(x.key,x.source)) for x in fresh.units)!=tuple((x.key,x.source) for x in check.units):fail()
        return result

def require(test):
    if not test:raise GameAssetError('icon','Expected exact ISLAND icon dimensions, original alpha and AND masks')

def parse_icon(raw):
    require(type(raw) is bytes and len(raw)==359270 and raw[:6]==struct.pack('<HHH',0,1,4))
    shape=bytearray(raw)
    frames=[];cursor=70
    for i,w in enumerate((32,64,128,256)):
        start=cursor+40
        end=start+4*w*w
        size=40+4*w*w+w*w//8
        require(struct.unpack_from('<BBBBHHII',raw,6+i*16)==(w%256,w%256,0,0,1,32,size,cursor))
        require(struct.unpack_from('<IiiHHIIiiII',raw,cursor)==(40,w,w*2,1,32,0,size-40,0,0,0,0))
        data=bytearray()
        for j in reversed(range(w)):
            row=bytearray(raw[start+j*w*4:start+(j+1)*w*4])
            row[0::4],row[2::4]=row[2::4],row[0::4]
            data.extend(row)
        for channel in (0,1,2):shape[start+channel:end:4]=bytes(w*w)
        frames.append((w,start,bytes(data)))
        cursor+=size
    require(cursor==len(raw))
    return frames,sha256(shape).hexdigest()

class Icon:
    api_version=1
    codec_id='vn_island_settings:icon-rgb'
    version='1.0.0'
    can_write=True
    parallel_decode=False
    def validate_config(self,config):require(config==SCOPE)
    def decode(self,raw,config):
        self.validate_config(config)
        items,pin=parse_icon(raw)
        require(pin==ICON_PIN)
        frames=tuple(ImageFrame(str(w),encode_rgba_png(w,w,rgba),w,w) for w,_,rgba in items)
        return ImageDocument(self.codec_id,raw,frames)
    def encode(self,document,replacements,config):
        require(type(document) is ImageDocument and isinstance(replacements,Mapping) and len(replacements)<=4)
        fresh=self.decode(document.raw,config)
        require(fresh==document and set(replacements)<={x.frame_id for x in fresh.frames})
        result=bytearray(document.raw)
        for w,start,rgba in parse_icon(document.raw)[0]:
            key=str(w)
            if key not in replacements:continue
            val=replacements[key]
            require(type(val) is bytes and 24<=len(val)<=1024**2 and val[16:24]==struct.pack('>II',w,w))
            width,height,pix=decode_png_rgba(val)
            require((width,height)==(w,w) and pix[3::4]==rgba[3::4])
            for j in range(w):
                row=bytearray(pix[j*w*4:(j+1)*w*4])
                row[0::4],row[2::4]=row[2::4],row[0::4]
                at=start+(w-1-j)*w*4
                result[at:at+w*4]=row
        checked=self.decode(bytes(result),config)
        for a,b in zip(fresh.frames,checked.frames,strict=True):
            require(decode_png_rgba(replacements.get(a.frame_id,a.png))==decode_png_rgba(b.png))
        return bytes(result)

def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_island_settings:loose'))
    context.register_format(Settings())
    context.register_image_codec(Icon())
