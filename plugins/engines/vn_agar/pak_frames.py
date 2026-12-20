# SPDX-License-Identifier: GPL-3.0-only
"""Expose selected fixed-size DR2 PAK entries as individually editable frames."""

from collections.abc import Mapping
from io import BytesIO
import re

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame

from .dr2_tga import CONFIG as TGA_CONFIG, HEADER, SHADE_TRAILER, TRUEVISION_TRAILER, Danganronpa2Tga, layout


CODEC = 'vn_agar:dr2-pak-tga'
VARIANT = 'dr2-pak-tga-fixed-slot-v1'
CATALOG_VARIANT = 'dr2-pak-tga-scanned-fixed-layout-v1'
PAK_CONFIG = {'variant':'dangan-pak-offset-list-v1'}
SLOT = re.compile(r'blob-[0-9]{6}\Z')
MAX_PACKAGE_BYTES = 128*1024**2
MAX_SLOTS = 1024
MAX_DOCUMENT_PIXELS = 16_000_000


def split_alignment(raw):
    if len(raw)<HEADER.size:
        raise GameAssetError('header','Nested TGA header is incomplete')
    _,_,_,_,count,entry,_,_,width,height,bits,_ = HEADER.unpack_from(raw)
    end = HEADER.size+count*(entry//8)+width*height*(bits//8)
    if not end <= len(raw) <= end+len(SHADE_TRAILER)+15:
        raise GameAssetError('trailer','Nested TGA does not fit in its original slot')
    tail = raw[end:]
    if 1<=len(tail)<=15 and not any(tail):
        return raw[:end],tail
    for trailer in (TRUEVISION_TRAILER,SHADE_TRAILER):
        padding = tail[len(trailer):]
        if tail.startswith(trailer) and 1<=len(padding)<=15 and not any(padding):
            return raw[:end+len(trailer)],padding
    return raw,b''


class Dr2PakFrames:
    api_version = 1
    codec_id = CODEC
    version = '1.1.0'
    can_write = True
    parallel_decode = True

    def __init__(self, package):
        if (package.codec_id,package.version)!=('vn_agar:pak','1.0.0'):
            raise GameAssetError('codec','Expected the qualified Danganronpa offset-list PAK adapter')
        self.package = package
        self.tga = Danganronpa2Tga()

    @staticmethod
    def validate_config(config):
        if isinstance(config,Mapping) and dict(config)=={'variant':CATALOG_VARIANT}:
            return
        if not isinstance(config,Mapping) or set(config)!={'variant','slots'} or config['variant']!=VARIANT:
            raise GameAssetError('config','Select the fixed-slot Danganronpa 2 PAK image variant')
        slots = config['slots']
        if (type(slots) not in (list,tuple) or not 1<=len(slots)<=MAX_SLOTS
                or any(type(slot) is not str or not SLOT.fullmatch(slot) for slot in slots)
                or list(slots)!=sorted(set(slots))):
            raise GameAssetError('config','PAK image slots must be unique and follow native index order')

    def _index(self, raw):
        if type(raw) is not bytes or not 8<=len(raw)<=MAX_PACKAGE_BYTES:
            raise GameAssetError('limit','Native image PAK exceeds the image byte budget')
        return self.package.inspect(BytesIO(raw),PAK_CONFIG)

    def _frame(self, raw, member):
        start = member.state.offset
        pixels,alignment = split_alignment(raw[start:start+member.size])
        return self.tga.decode(pixels,TGA_CONFIG),alignment

    @staticmethod
    def _slots(raw, index, config):
        if config['variant']==VARIANT:
            return tuple(config['slots'])
        slots = []
        pixels = 0
        for member in index.members:
            start = member.state.offset
            header = raw[start:start+HEADER.size]
            if member.size<HEADER.size or header[0] or header[1] not in (0,1) or header[2] not in (1,2):
                continue
            try:
                data,_ = split_alignment(raw[start:start+member.size])
                native = layout(data)
            except GameAssetError:
                continue
            pixels += native.width*native.height
            slots.append(member.key)
            if pixels>MAX_DOCUMENT_PIXELS or len(slots)>MAX_SLOTS:
                raise GameAssetError('limit','Nested TGA frames exceed the qualified PAK decode budget')
        if not slots:
            raise GameAssetError('image','Pinned DR2 PAK has no qualified native TGA frames')
        return tuple(slots)

    def decode(self, raw, config):
        self.validate_config(config)
        index = self._index(raw)
        frames = []
        for key in self._slots(raw,index,config):
            image,_ = self._frame(raw,index.member(key))
            frame, = image.frames
            frames.append(ImageFrame(key,frame.png,frame.width,frame.height))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id or not isinstance(replacements,Mapping):
            raise GameAssetError('contract','Expected a decoded DR2 image PAK and frame mapping')
        keys = tuple(frame.frame_id for frame in document.frames)
        index = self._index(document.raw)
        if keys!=self._slots(document.raw,index,config) or set(replacements)-set(keys):
            raise GameAssetError('unknown_frame','PAK image replacements must address declared native slots')
        if not replacements:
            return document.raw
        result = bytearray(document.raw)
        for key,replacement in replacements.items():
            member = index.member(key)
            image,alignment = self._frame(document.raw,member)
            frame, = image.frames
            value = self.tga.encode(image,{frame.frame_id:replacement},TGA_CONFIG)+alignment
            if len(value)!=member.size:
                raise GameAssetError('layout','Rebuilt PAK graphics must retain their original slot extents')
            start = member.state.offset
            result[start:start+member.size] = value
        output = bytes(result)
        if self._index(output).state!=index.state:
            raise GameAssetError('layout','Rebuilt PAK image changed its native offset index')
        return output
