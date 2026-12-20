# SPDX-License-Identifier: GPL-3.0-only
"""Fixed editable slots in two pinned unsigned No Sleep Windows executables."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack, pack_into, unpack_from
from zlib import crc32

from PIL import Image
from scriptneko.sdk import (
    ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, ImageDocument, ImageFrame, Unit,
    decode_png_rgba, encode_rgba_png,
)

from .display_label import DisplayLabelFormat, SCOPE, heap_flag, value_and_shape
from .launcher_layouts import BANNER_METADATA, CARRIERS, DISPLAY_LAUNCHER, DISPLAY_WIDTHS


ARCHIVE='vn_nosleep_launcher:exact-unsigned-pe'
FORMAT='vn_nosleep_launcher:window-label'
PNG='vn_nosleep_launcher:png'
VERSION='1.0.0'
MAGIC=b'\x89PNG\r\n\x1a\n'
MAX_PNG=2*1024**2


def need(condition,message,code='variant'):
    if not condition:
        raise GameAssetError(code,message)


def checksum(raw,field):
    value=0
    for at in range(0,len(raw),2):
        if not field<=at<field+4:
            value+=raw[at]|((raw[at+1] if at+1<len(raw) else 0)<<8)
            value=(value&65535)+(value>>16)
    return ((value&65535)+(value>>16)+len(raw))&0xffffffff


def bitmap(native,width):
    need(unpack_from('<IiiHHI',native)==(40,width,2*width,1,32,0),'Unexpected native icon bitmap header')
    end=width*width*4+40
    need(len(native)==end+((width+31)//32)*4*width,'Unexpected native icon mask extent')
    return Image.frombytes('RGBA',(width,width),native[40:end],'raw','BGRA',0,-1)


def changed_icon(native,png,width):
    before=bitmap(native,width)
    w,h,edited=decode_png_rgba(png)
    need((w,h)==(width,width) and edited[3::4]==before.tobytes()[3::4],
         'Keep the native icon dimensions and alpha channel','geometry')
    if edited==before.tobytes():
        return native
    with Image.frombytes('RGBA',(w,h),edited) as view:
        bgra=view.tobytes('raw','BGRA')
    row=w*4
    return native[:40]+b''.join(bgra[at:at+row] for at in range(row*(h-1),-1,-row))+native[40+len(bgra):]


def icon_png(native,width):
    with bitmap(native,width) as image:
        return encode_rgba_png(width,width,image.tobytes())


def structural_hash(raw,spec):
    result=bytearray(raw)
    field=spec['checksum']
    result[field:field+4]=bytes(4)
    for _,at,size,kind,width in spec['members']:
        if kind=='icon':
            for channel in range(3):
                result[at+40+channel:at+40+width*width*4:4]=bytes(width*width)
        else:
            result[at:at+size]=bytes(size)
    return sha256(result).hexdigest()


def chunks(png):
    need(MAGIC==png[:8] and len(png)<=MAX_PNG,'Expected bounded native PNG')
    at=8
    output=[]
    while at<len(png):
        need(at+12<=len(png) and len(output)<256,'Truncated native PNG extent')
        size,kind=unpack_from('>I4s',png,at)
        end=at+size+12
        need(end<=len(png) and crc32(png[at+4:end-4])==unpack_from('>I',png,end-4)[0],
             'PNG chunk length or checksum differs')
        output.append((kind,png[at:end]))
        at=end
    need(len(output)>=3 and output[0][0]==b'IHDR' and output[-1][0]==b'IEND'
         and sum(kind==b'IHDR' for kind,_ in output)==sum(kind==b'IEND' for kind,_ in output)==1
         and any(kind==b'IDAT' for kind,_ in output),'Missing native PNG chunk')
    return output


def changed_banner(native,png):
    w,h,rgba=decode_png_rgba(png)
    need((w,h)==(700,300) and rgba[3::4]==bytes([255])*(w*h),'Keep an opaque 700 × 300 launcher banner','geometry')
    if decode_png_rgba(native)[2]==rgba:
        return native
    initial=chunks(native)
    packed=BytesIO()
    with Image.frombytes('RGBA',(w,h),rgba) as image:
        with image.convert('RGB') as rgb:
            rgb.save(packed,format='PNG',optimize=True)
    projected=chunks(packed.getvalue())
    need(projected[0]==initial[0],'Unexpected native banner color layout')
    payload=[encoded for kind,encoded in projected if kind==b'IDAT']
    first=next(i for i,(kind,_) in enumerate(initial) if kind==b'IDAT')
    stock=[encoded for kind,encoded in initial if kind!=b'IDAT']
    padding=len(native)-8-sum(map(len,payload+stock))
    need(padding==0 or padding>=12,'Edited banner exceeds its original PNG byte slot','limit')
    fill=[]
    if padding:
        chunk=b'snAd'+bytes(padding-12)
        fill=[pack('>I',len(chunk)-4)+chunk+pack('>I',crc32(chunk))]
    output=MAGIC+b''.join(stock[:first]+payload+stock[first:-1]+fill+stock[-1:])
    need(len(output)==len(native) and decode_png_rgba(output)==(w,h,rgba),'Native banner failed fresh readback')
    return output


def verify_banner(raw,name):
    records=chunks(raw)
    padding=[encoded for kind,encoded in records if kind==b'snAd']
    need(not padding or (len(padding)==1 and records[-2][0]==b'snAd' and not any(padding[0][8:-4])),
         'Unexpected padding in edited native PNG')
    immutable=b''.join(encoded for kind,encoded in records if kind not in (b'IDAT',b'snAd'))
    need(sha256(immutable).hexdigest()==BANNER_METADATA[name],'Native PNG metadata changed')
    width,height,rgba=decode_png_rgba(raw)
    need((width,height)==(700,300) and rgba[3::4]==bytes([255])*(width*height),'Unexpected banner layout')


class LauncherImage:
    codec_id=PNG
    version=VERSION
    api_version=1
    can_write=True

    @staticmethod
    def validate_config(config):
        need(isinstance(config,Mapping) and set(config)=={'kind'} and config['kind'] in ('icon','banner'),
             'Select an exact launcher image type','config')

    def decode(self,raw,config):
        self.validate_config(config)
        if config['kind']=='icon':
            need(len(raw)>=40,'Truncated icon')
            width=unpack_from('<i',raw,4)[0]
            need(0<width<=256,'Unexpected icon width')
            height=width
            png=icon_png(raw,width)
        else:
            width,height,pixels=decode_png_rgba(raw)
            need((width,height)==(700,300),'Unexpected banner dimensions','geometry')
            png=encode_rgba_png(width,height,pixels)
        return ImageDocument(PNG,raw,(ImageFrame('frame',png,width,height),),config['kind'])

    def encode(self,document,replacements,config):
        fresh=self.decode(document.raw,config)
        need(fresh==document and fresh.state==document.state and isinstance(replacements,Mapping)
             and set(replacements)<={'frame'},'Launcher image snapshot differs','snapshot')
        if 'frame' not in replacements:
            return document.raw
        if fresh.state=='icon':
            return changed_icon(document.raw,replacements['frame'],fresh.frames[0].width)
        return changed_banner(document.raw,replacements['frame'])


def label(raw):
    try:
        value=raw.decode('utf-16le')
    except UnicodeDecodeError as error:
        raise FormatError('literal','Invalid launcher label encoding') from error
    if len(raw) not in (16,20) or not value.strip() or any(not char.isprintable() for char in value):
        raise FormatError('literal','Use a printable fixed-width launcher label')
    return value


class LabelFormat:
    format_id=FORMAT
    version=VERSION
    api_version=1

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':'english-window-mode-v1'}:
            raise FormatError('config','Select the exact English window-mode label')

    def parse(self,raw,config):
        self.validate_config(config)
        return Document(FORMAT,raw,(Unit('label',label(raw),order=0),),None)

    def render(self,document,translations,config):
        checked=self.parse(document.raw,config)
        if document!=checked or not isinstance(translations,Mapping) or set(translations)-{'label'}:
            raise FormatError('snapshot','Launcher label snapshot differs')
        target=translations.get('label',checked.units[0].source)
        try:
            raw=target.encode('utf-16le')
        except (AttributeError,UnicodeError) as error:
            raise FormatError('literal','Invalid launcher label') from error
        if len(raw)!=len(document.raw):
            raise FormatError('geometry','Use the original UTF-16 label length')
        if heap_flag(raw)!=heap_flag(document.raw):
            raise FormatError('literal','This launcher recipe requires the original #US character flag')
        label(raw)
        return raw


class LauncherArchive:
    codec_id=ARCHIVE
    api_version=1
    version=VERSION
    can_write=True

    @staticmethod
    def validate_config(config):
        need(isinstance(config,Mapping) and (
            (set(config)=={'carrier'} and type(config['carrier']) is str and config['carrier'] in CARRIERS)
            or dict(config)=={'carrier':'Launcher.exe','scope':SCOPE}), 'Select an exact unsigned launcher','config')

    def capture(self,source,config):
        self.validate_config(config)
        spec=DISPLAY_LAUNCHER if 'scope' in config else CARRIERS[config['carrier']]
        source.seek(0)
        raw=source.read(spec['size']+1)
        fingerprint=sha256(raw).hexdigest()
        if fingerprint!=spec['sha256']:
            field=spec['checksum']
            need(len(raw)==spec['size'] and structural_hash(raw,spec)==spec['masked']
                 and unpack_from('<I',raw,field)[0]==checksum(raw,field),'Exact launcher source differs','source_fingerprint')
            for name,at,size,kind,_ in spec['members']:
                if kind=='banner':
                    verify_banner(raw[at:at+size],name)
                elif kind=='label':
                    label(raw[at:at+size])
                elif kind=='display-label':
                    need(value_and_shape(raw[at:at+size])[1]==DISPLAY_WIDTHS[name],
                         'Launcher line boundaries changed','geometry')
        index=ArchiveIndex(ARCHIVE,tuple(ArchiveMember(str(i),name,size)
                           for i,(name,_,size,_,_) in enumerate(spec['members'])),fingerprint)
        return raw,spec,index

    def inspect(self,source,config):
        return self.capture(source,config)[2]

    def read_member(self,source,index,member_key,output,config):
        raw,spec,fresh=self.capture(source,config)
        need(index==fresh and index.state==fresh.state,'Launcher source snapshot changed','snapshot')
        fresh.member(member_key)
        _,at,size,_,_=spec['members'][int(member_key)]
        output.write(raw[at:at+size])

    def rebuild(self,source,index,replacements,output,config):
        raw,spec,fresh=self.capture(source,config)
        need(index==fresh and index.state==fresh.state and output is not source,'Launcher source snapshot changed','snapshot')
        need(fresh.state==spec['sha256'],'Rebuild requires the exact stock executable','source_fingerprint')
        changed=bytearray(raw)
        for member_key,stream in replacements.items():
            fresh.member(member_key)
            name,at,size,kind,_=spec['members'][int(member_key)]
            stream.seek(0)
            supplied=stream.read(MAX_PNG+1)
            need(len(supplied)==size,'Launcher edit crosses a fixed extent','geometry')
            if kind=='banner':
                verify_banner(supplied,name)
            elif kind=='label':
                label(supplied)
                need(heap_flag(supplied)==raw[at+size],'Launcher #US flag changed','geometry')
            elif kind=='display-label':
                need(value_and_shape(supplied)[1]==DISPLAY_WIDTHS[name],
                     'Launcher line boundaries changed','geometry')
            changed[at:at+size]=supplied
        need(structural_hash(changed,spec)==spec['masked'],'Launcher native metadata changed','snapshot')
        if changed!=raw:
            field=spec['checksum']
            pack_into('<I',changed,field,checksum(changed,field))
        output.write(changed)


def setup(context):
    context.register_archive_codec(LauncherArchive())
    context.register_format(LabelFormat())
    context.register_format(DisplayLabelFormat())
    context.register_image_codec(LauncherImage())
