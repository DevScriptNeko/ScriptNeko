# SPDX-License-Identifier: GPL-3.0-only
"""Bounded two-mask transport for the unsigned Ward 5.6.4p4 assembly's data section."""

from hashlib import sha256
from struct import iter_unpack,pack

from scriptneko.sdk import (ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

from .archive import _aliases, _size, _write
from .freeze import configuration, mapping


ARCHIVE_CODEC = 'vn_unity_container:ward-placebo-dot-mask-slices'
IMAGE_CODEC = 'vn_unity_container:ward-placebo-dot-mask'
VARIANT = 'ward-5.6.4p4-unsigned-placebo-dot-masks-v1'
WIDTH = 5
SLICES = {'placebo-a':(3066952,71),'placebo-b':(3068376,70)}
FILE_SIZE = 3072512
UNCHANGED_REGION_SHA256 = 'bed0058d0ebc9abcfb32dc29bb49374d7740d0920ba96b5ecff8197960725e3e'
PIXELS = (bytes(4),b'\xff'*4)


def invalid(reason):
    raise GameAssetError('ward_placebo_mask',reason)


def admitted_config(config):
    try:
        frozen = configuration(config)
    except ValueError as error:
        raise GameAssetError('config','Cannot capture fixed Ward Placebo mask configuration') from error
    if frozen!={'variant':VARIANT}:
        invalid('Select the exact unsigned Ward Placebo mask variant')


def native_mask(raw, height):
    if type(raw) is not bytes or len(raw)!=WIDTH*height*4:
        invalid('Placebo mask exceeds the fixed native binary bitmap dimensions')
    points = tuple(value for value, in iter_unpack('<I',raw))
    if any(value not in (0,1) for value in points):
        invalid('Placebo mask cells must be native zero or one')
    return points


def binary_layout(raw):
    if type(raw) is not bytes or len(raw)!=FILE_SIZE:
        invalid('Ward managed data source does not match the pinned file size')
    untouched = bytearray(raw)
    for offset,height in SLICES.values():
        size = WIDTH*height*4
        native_mask(raw[offset:offset+size],height)
        untouched[offset:offset+size] = bytes(size)
    if sha256(untouched).hexdigest()!=UNCHANGED_REGION_SHA256:
        invalid('Ward CLI metadata, executable instructions or unqualified data changed')


class WardPlaceboMaskArchive:
    api_version = 1
    version = '1.0.0'
    can_write = True
    codec_id = ARCHIVE_CODEC
    validate_config = staticmethod(admitted_config)

    def __init__(self,cancellation=None):
        self.cancellation = cancellation

    def capture(self,source):
        if self.cancellation is not None:
            self.cancellation.check()
        source.seek(0)
        raw = source.read(FILE_SIZE+1)
        binary_layout(raw)
        index = ArchiveIndex(self.codec_id,tuple(ArchiveMember(key,key+'.ward-dots',WIDTH*height*4)
                             for key,(_,height) in SLICES.items()),sha256(raw).hexdigest())
        return raw,index

    def inspect(self,source,config):
        self.validate_config(config)
        return self.capture(source)[1]

    def checked(self,source,index,config):
        self.validate_config(config)
        raw,current = self.capture(source)
        if type(index) is not ArchiveIndex or index!=current or index.state!=current.state:
            invalid('Ward Placebo archive snapshot changed')
        return raw,current

    def read_member(self,source,index,member_key,output,config):
        if _aliases(source,output):
            invalid('Ward Placebo projections require distinct streams')
        raw,current = self.checked(source,index,config)
        member = current.member(member_key)
        offset,_ = SLICES[member.key]
        _write(output,raw[offset:offset+member.size])

    def rebuild(self,source,index,replacements,output,config):
        if _aliases(source,output) or _size(output)!=0:
            invalid('Ward Placebo requires a distinct empty output stream')
        raw,current = self.checked(source,index,config)
        try:
            replacements = mapping(replacements,len(SLICES))
        except ValueError as error:
            raise GameAssetError('mapping','Cannot capture fixed Ward Placebo replacements') from error
        changed = bytearray(raw)
        for key, incoming in replacements.items():
            member = current.member(key)
            if _aliases(incoming,source) or _aliases(incoming,output):
                invalid('Ward Placebo replacements require distinct streams')
            offset,height = SLICES[member.key]
            incoming.seek(0)
            value = incoming.read(member.size+1)
            native_mask(value,height)
            changed[offset:offset+member.size] = value
        rebuilt = bytes(changed)
        binary_layout(rebuilt)
        if self.checked(source,index,config)[0]!=raw:
            invalid('Ward Placebo source changed during native rebuild')
        _write(output,rebuilt)


class WardPlaceboMaskImage:
    api_version = 1
    version = '1.0.0'
    can_write = True
    parallel_decode = True
    codec_id = IMAGE_CODEC
    validate_config = staticmethod(admitted_config)

    def decode(self,raw,config):
        self.validate_config(config)
        height = len(raw)//(WIDTH*4) if type(raw) is bytes else 0
        if height not in (70,71):
            invalid('Select one of the two original Ward Placebo masks')
        rgb = b''.join(PIXELS[bit] for bit in native_mask(raw,height))
        return ImageDocument(self.codec_id,raw,(ImageFrame('dots',encode_rgba_png(WIDTH,height,rgb),WIDTH,height),),height)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id:
            invalid('Select an original Ward Placebo mask snapshot')
        canonical = self.decode(document.raw,config)
        if canonical!=document or canonical.state!=document.state:
            invalid('Ward Placebo native image snapshot changed')
        try:
            replacements = mapping(replacements,1)
        except ValueError as error:
            raise GameAssetError('mapping','Cannot capture the single Ward Placebo frame') from error
        if not replacements:
            return canonical.raw
        png = replacements.get('dots')
        if type(png) is not bytes or len(png)>65536:
            invalid('Expected a bounded Ward Placebo PNG')
        height = canonical.state
        width,recovered,rgba = decode_png_rgba(png)
        if (width,recovered)!=(WIDTH,height):
            invalid('Ward Placebo mask dimensions must stay native')
        pixels = tuple(rgba[i:i+4] for i in range(0,len(rgba),4))
        if any(pixel not in PIXELS for pixel in pixels):
            invalid('Ward Placebo mask must be opaque white or transparent black')
        return b''.join(pack('<I',PIXELS.index(pixel)) for pixel in pixels)
