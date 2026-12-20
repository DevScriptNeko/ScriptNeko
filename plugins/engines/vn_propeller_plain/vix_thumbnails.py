# SPDX-License-Identifier: GPL-3.0-only
"""Bounded editable JPEG thumbnail records in the observed ViX catalogs."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, RasterImageCodec


FORMAT = 'vn_propeller_plain:vix-thumbnails'
CONFIG = {'variant':'vix-2ff-imaged-folder-jpeg-v1'}
NATIVE_JPEG = {'format':'jpeg'}
JPEG = RasterImageCodec('vn_propeller_plain:vix-jpeg')
HEADER = b'ViX \x00\xff\x02\xff'
FIELD = Struct('<HI')
U32 = Struct('<I')
DIMENSIONS = Struct('<III')
TAGS = (3,7,8,9,10,11,14,12,13)
SIZES = {7:4,8:4,9:12,10:12,11:7,14:7,12:4}
NAME = re.compile(rb'[a-zA-Z0-9_]{2,80}\.(?:mgr|bmp|png|psd|jpg)')
MAX_BYTES = 8 * 1024**2
MAX_THUMB = 64 * 1024
MAX_ENTRIES = 512


def require(valid,message,code='layout'):
    if not valid:
        raise GameAssetError(code,message)


@dataclass(frozen=True)
class Entry:
    start: int
    end: int
    name: str
    width: int
    height: int
    total_offset: int
    jpeg_offset: int


def field(raw,position,expected,maximum):
    require(position+FIELD.size<=len(raw),'ViX field header is truncated')
    tag,length = FIELD.unpack_from(raw,position)
    first = position+FIELD.size
    end = first+length
    require(tag==expected and 0<length<=maximum and end<=len(raw),'ViX field has an unexpected tag or extent')
    return first,end


def layout(raw):
    require(type(raw) is bytes and 12<len(raw)<=MAX_BYTES and raw.startswith(HEADER),'Invalid ViX catalog header')
    first,end = field(raw,6,0xff02,512)
    folder = raw[first:end]
    require(folder.endswith(b'\0') and re.match(rb'^[A-Za-z]:\\',folder) is not None,
            'Expected a ViX development folder field')
    position,end = field(raw,end,0xff03,256)
    require(raw[position:end].endswith(b'\0') and raw[end:end+2]==b'\x01\xff','Invalid ViX folder closure')
    position = end+2
    header_end = position
    discovered = []
    names = set()
    while position<len(raw):
        start = position
        require(len(discovered)<MAX_ENTRIES and raw[start:start+2]==b'\1\0','Invalid ViX entry starter')
        position += 2
        offsets = {}
        for tag in TAGS:
            first,position = field(raw,position,tag,SIZES.get(tag,MAX_THUMB if tag==13 else 96))
            if tag in SIZES:
                require(position-first==SIZES[tag],'Unexpected ViX metadata field size')
            offsets[tag] = (first,position)
        require(raw[position:position+2]==b'\2\0','Invalid ViX entry terminator')
        position += 2
        first,last = offsets[3]
        filename = raw[first:last-1]
        require(raw[last-1]==0 and NAME.fullmatch(filename) is not None,'Unsupported ViX thumbnail name')
        name = filename.decode('ascii').lower()
        require(name not in names,'Duplicate ViX thumbnail name')
        names.add(name)
        width,height,depth = DIMENSIONS.unpack_from(raw,offsets[10][0])
        require(0<width<=120 and 0<height<=90 and depth==24,'Unexpected ViX preview dimensions')
        total = offsets[12][0]
        preview,end = offsets[13]
        require(U32.unpack_from(raw,total)[0]==position-start,'ViX record size does not match field boundaries')
        require(raw[preview:preview+2]==b'\xff\xd8' and raw[end-2:end]==b'\xff\xd9','Expected a complete ViX JPEG thumbnail')
        discovered.append(Entry(start,position,name,width,height,total,preview))
    require(discovered and position==len(raw),'Empty or incomplete ViX catalog')
    return header_end,tuple(discovered)


def native_image(raw,entry):
    result = JPEG.decode(raw[entry.jpeg_offset:entry.end-2],NATIVE_JPEG)
    require(len(result.frames)==1 and (result.frames[0].width,result.frames[0].height)==(entry.width,entry.height),
            'ViX thumbnail differs from its declared dimensions')
    return result


class VixThumbnails:
    api_version = 1
    codec_id = FORMAT
    version = '1.0.0'
    can_write = True

    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'Select the observed ViX JPEG catalog variant','config')

    def decode(self,raw,config):
        self.validate_config(config)
        _,entries = layout(raw)
        frames = tuple(ImageFrame(entry.name,native_image(raw,entry).frames[0].png,entry.width,entry.height)
                       for entry in entries)
        return ImageDocument(self.codec_id,raw,frames)

    def encode(self,document,replacements,config):
        require(type(document) is ImageDocument and isinstance(replacements,Mapping),'Expected a ViX image and replacement mapping','image')
        baseline = self.decode(document.raw,config)
        require(document==baseline and document.state is None and all(frame.state is None for frame in document.frames),
                'ViX frames differ from their native source','snapshot')
        edits = dict(replacements)
        require(len(edits)==len(replacements) and edits.keys()<={frame.frame_id for frame in baseline.frames},
                'Unrecognized ViX thumbnail requested','mapping')
        if not edits:
            return baseline.raw
        raw = baseline.raw
        header_end,entries = layout(raw)
        parts=[raw[:header_end]]
        for entry in entries:
            if entry.name not in edits:
                parts.append(raw[entry.start:entry.end])
                continue
            source = native_image(raw,entry)
            image = JPEG.encode(source,{source.frames[0].frame_id:edits[entry.name]},NATIVE_JPEG)
            require(0<len(image)<=MAX_THUMB,'Replacement JPEG exceeds the ViX thumbnail extent budget','limit')
            change = len(image)-(entry.end-2-entry.jpeg_offset)
            parts.extend((raw[entry.start:entry.total_offset],U32.pack(entry.end-entry.start+change),
                          raw[entry.total_offset+4:entry.jpeg_offset-4],U32.pack(len(image)),
                          image,raw[entry.end-2:entry.end]))
        rebuilt = b''.join(parts)
        _,fresh = layout(rebuilt)
        require([(e.name,e.width,e.height) for e in entries]==[(e.name,e.width,e.height) for e in fresh],
                'ViX edit changed catalog identities or geometry')
        return rebuilt
