# SPDX-License-Identifier: GPL-3.0-only
"""Exact Windows DR2 icon image variants, independent of model geometry."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import Struct
from zlib import compress, crc32

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
COMMON_PREFIX = 'Dr2/data/all/icon/'
SAVE_PREFIX = 'Dr2/data/us/save_icon/'
ICO_MEMBER = COMMON_PREFIX+'DR2.ico'
ICO_SIZES = (256,64,48,32,16)
ICO_ENTRY = Struct('<BBBBHHII')
BITMAP_HEADER = Struct('<IiiHHIIiiII')
PNG_MEMBERS = {
    **{f'{COMMON_PREFIX}DR2_{size}.png':(size,size,4,(b'pHYs',b'iCCP',b'cHRM'))
       for size in (16,32,64,128,256,512,1024)},
    **{SAVE_PREFIX+name:(160,90,3,(b'tEXt',)) for name in ('icon.PNG','icon_empty.PNG')},
}
ICO_PNG = (256,256,4,())


@dataclass(frozen=True)
class Snapshot:
    member: str
    raw: bytes
    frames: tuple


@dataclass(frozen=True)
class IconFrame:
    width: int
    directory: tuple
    raw: bytes

    @property
    def key(self):
        return f'icon-{self.width}'


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code,message)


def png_parts(raw,shape):
    width,height,channels,metadata = shape
    require(type(raw) is bytes and 33<=len(raw)<=8*1024**2 and raw.startswith(PNG_SIGNATURE),
            'image','Expected a bounded PNG icon')
    parts = []
    offset = len(PNG_SIGNATURE)
    while offset<len(raw):
        size = int.from_bytes(raw[offset:offset+4],'big')
        stop = offset+size+12
        require(stop<=len(raw),'image','Truncated PNG icon chunk')
        kind = raw[offset+4:offset+8]
        checked = raw[offset+4:stop-4]
        require(crc32(checked)==int.from_bytes(raw[stop-4:stop],'big'),'image','Invalid PNG icon checksum')
        parts.append((kind,raw[offset:stop]))
        offset = stop
    kinds = tuple(kind for kind,_ in parts)
    before = (b'IHDR',)+metadata
    require(kinds[:len(before)]==before and kinds[-1:]==(b'IEND',)
            and len(kinds)>len(before)+1 and set(kinds[len(before):-1])=={b'IDAT'},
            'variant','Unexpected PNG icon chunk order')
    header = width.to_bytes(4,'big')+height.to_bytes(4,'big')+bytes((8,6 if channels==4 else 2,0,0,0))
    require(parts[0][1][8:-4]==header and parts[-1][1]==png_chunk(b'IEND',b''),
            'variant','PNG icon must keep original dimensions, 8-bit color mode and interlace')
    return parts


def png_chunk(kind,data):
    body = kind+data
    return len(data).to_bytes(4,'big')+body+crc32(body).to_bytes(4,'big')


def png_pixels(raw,shape):
    png_parts(raw,shape)
    return decode_png_rgba(raw)[2]


def png_replace(raw,shape,before,rgba):
    if before==rgba:
        return raw
    width,height,channels,_ = shape
    if channels==3:
        require(rgba[3::4]==bytes((255,))*(width*height),'nonrepresentable','RGB icon cannot store transparency')
        pixels = bytearray(width*height*3)
        for channel in range(3):
            pixels[channel::3] = rgba[channel::4]
    else:
        pixels = rgba
    stride = width*channels
    filtered = b''.join(b'\0'+pixels[start:start+stride] for start in range(0,len(pixels),stride))
    encoded = png_chunk(b'IDAT',compress(filtered))
    parts = png_parts(raw,shape)
    chunks = [chunk for kind,chunk in parts if kind!=b'IDAT']
    chunks.insert(-1,encoded)
    return PNG_SIGNATURE+b''.join(chunks)


def parse_ico(raw):
    directory_end = 6+len(ICO_SIZES)*ICO_ENTRY.size
    require(type(raw) is bytes and directory_end<=len(raw)<=2*1024**2 and raw[:6]==b'\0\0\x01\0\x05\0',
            'variant','DR2 ICO requires its five-frame directory')
    cursor = directory_end
    frames = []
    for index,size in enumerate(ICO_SIZES):
        fields = ICO_ENTRY.unpack_from(raw,6+index*ICO_ENTRY.size)
        w,h,palette,reserved,planes,depth,length,start = fields
        byte_size = size%256
        require((w,h,palette,reserved,planes,depth)==(byte_size,byte_size,0,0,1,32)
                and start==cursor and 0<length<=len(raw)-start,
                'variant','Unexpected ICO frame geometry, directory metadata or extent')
        cursor += length
        native = raw[start:cursor]
        if index==0:
            png_parts(native,ICO_PNG)
        else:
            bitmap_pixels = size*size*4
            mask_size = ((size+31)//32)*4*size
            require(len(native)==BITMAP_HEADER.size+bitmap_pixels+mask_size,
                    'variant','Unexpected ICO DIB and mask extent')
            header,width,height,planes,depth,image_type,*_ = BITMAP_HEADER.unpack_from(native)
            require((header,width,height,planes,depth,image_type)==(40,size,size*2,1,32,0),
                    'variant','Expected a bottom-up uncompressed 32-bit ICO bitmap')
        frames.append(IconFrame(size,fields[:6],native))
    require(cursor==len(raw),'variant','Unexpected bytes following ICO image frames')
    return tuple(frames)


def ico_pixels(raw,frames):
    try:
        with Image.open(BytesIO(raw)) as icon:
            return tuple(icon.ico.getimage((frame.width,frame.width)).convert('RGBA').tobytes() for frame in frames)
    except (AttributeError,OSError,ValueError) as error:
        raise GameAssetError('image','ICO decoder refused a native frame') from error


def dib_replace(frame,before,rgba):
    if before==rgba:
        return frame.raw
    require(before[3::4]==rgba[3::4],'nonrepresentable','DIB edits must preserve alpha and the original AND mask')
    size = frame.width
    native = bytearray(frame.raw)
    for y in range(size):
        start = y*size*4
        stop = start+size*4
        row = rgba[start:stop]
        if before[start:stop]==row:
            continue
        physical = BITMAP_HEADER.size+(size-1-y)*size*4
        for logical,native_channel in enumerate((2,1,0)):
            native[physical+native_channel:physical+size*4:4] = row[logical::4]
    return bytes(native)


def ico_replace(raw,frames,before,wanted):
    native = tuple(
        png_replace(frame.raw,ICO_PNG,previous,desired) if frame.width==256 else dib_replace(frame,previous,desired)
        for frame,previous,desired in zip(frames,before,wanted))
    if all(block==frame.raw for block,frame in zip(native,frames)):
        return raw
    directory = bytearray(raw[:6])
    cursor = 6+len(frames)*ICO_ENTRY.size
    for frame,block in zip(frames,native):
        directory.extend(ICO_ENTRY.pack(*frame.directory,len(block),cursor))
        cursor += len(block)
    edited = bytes(directory)+b''.join(native)
    require(ico_pixels(edited,parse_ico(edited))==wanted,'nonrepresentable','Fresh ICO decode disagrees with the edit')
    return edited


class Danganronpa2DirectIcons:
    api_version = 1
    codec_id = 'vn_agar:dr2-direct-icons'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and set(config)=={'member'} and type(config['member']) is str
                and config['member'] in {*PNG_MEMBERS,ICO_MEMBER},
                'config','Select an exact supported stock DR2 icon member')

    def decode(self,raw,config):
        self.validate_config(config)
        member = config['member']
        if member==ICO_MEMBER:
            native = parse_ico(raw)
            frames = tuple(ImageFrame(frame.key,encode_rgba_png(frame.width,frame.width,rgba),frame.width,frame.width)
                           for frame,rgba in zip(native,ico_pixels(raw,native)))
        else:
            width,height,*_ = shape = PNG_MEMBERS[member]
            frames = (ImageFrame('icon',encode_rgba_png(width,height,png_pixels(raw,shape)),width,height),)
        return ImageDocument(self.codec_id,raw,frames,state=Snapshot(member,raw,frames))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id==self.codec_id
                and type(document.state) is Snapshot and isinstance(replacements,Mapping),
                'contract','Expected an original DR2 icon document')
        snapshot = document.state
        require(snapshot.member==config['member'] and snapshot.raw==document.raw and snapshot.frames==document.frames,
                'contract','DR2 icon document no longer matches its native snapshot')
        require(set(replacements)<= {frame.frame_id for frame in document.frames},
                'unknown_frame','Unknown DR2 icon frame')
        if not replacements:
            return document.raw
        before,wanted = [],[]
        for frame in document.frames:
            previous = decode_png_rgba(frame.png)[2]
            width,height,target = decode_png_rgba(replacements.get(frame.frame_id,frame.png))
            require((width,height)==(frame.width,frame.height),'dimensions','DR2 icon dimensions must remain exact')
            before.append(previous)
            wanted.append(target)
        if snapshot.member==ICO_MEMBER:
            return ico_replace(document.raw,parse_ico(document.raw),tuple(before),tuple(wanted))
        return png_replace(document.raw,PNG_MEMBERS[snapshot.member],before[0],wanted[0])
