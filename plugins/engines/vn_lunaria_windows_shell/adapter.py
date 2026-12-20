# SPDX-License-Identifier: GPL-3.0-only
"""Exact 24-bit icon resources in the unsigned LUNARiA Windows executable."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import (ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)


ARCHIVE = 'vn_lunaria_windows_shell:exact-pe64-icon-groups'
IMAGE = 'vn_lunaria_windows_shell:fixed-24bit-icon'
ARCHIVE_CONFIG = {'variant':'lunaria-exact-pe64-shell-icons-v1'}
IMAGE_CONFIG = {'variant':'lunaria-24bit-xor-and-icon-v1'}
SIZE = 15608392
STOCK = '9743e6ac7713bdac04e4fd0b23e3352a972782e4bdc38ff0b72ee69922e529ce'
IMMUTABLE = '7aa775ca9435a625d6ea7c8e82d10c2a6687296d8676444c2bd59b14639d5d84'
SLOTS = ((5903952,872,16),(5904824,3240,32),(5908064,7336,48),(5915400,204840,256),
         (6120304,872,16),(6121176,3240,32),(6124416,7336,48),(6131752,204840,256))


def positions(raw):
    if type(raw) is not bytes or len(raw)<40:
        raise GameAssetError('geometry','A bounded LUNARiA icon header is required.')
    header,width,height,planes,bits,compression=unpack_from('<IiiHHI',raw)
    if (header,planes,bits,compression)!=(40,1,24,0) or width not in (16,32,48,256) or height!=2*width:
        raise GameAssetError('geometry','Expected a stock-size uncompressed 24-bit icon.')
    pitch=(width*24+31)//32*4
    mask_pitch=(width+31)//32*4
    mask=40+pitch*width
    if len(raw)!=mask+mask_pitch*width:
        raise GameAssetError('geometry','The icon pixels or AND mask do not fill their extent.')

    def rows():
        for y in range(width):
            flipped=width-1-y
            pixels=40+flipped*pitch
            bits=mask+flipped*mask_pitch
            for x in range(width):
                pixel=pixels+3*x
                visible=not raw[bits+x//8]&(0x80>>(x%8))
                yield pixel,visible

    return width,rows()


class FixedIcon:
    api_version=1
    version='1.0.0'
    codec_id=IMAGE
    can_write=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or config!=IMAGE_CONFIG:
            raise GameAssetError('config','Select the exact LUNARiA 24-bit icon.')

    def decode(self,raw,config):
        self.validate_config(config)
        width,rows=positions(raw)
        rgba=bytearray()
        for offset,visible in rows:
            rgba.extend(raw[offset:offset+3][::-1])
            rgba.append(255 if visible else 0)
        pixels=bytes(rgba)
        return ImageDocument(IMAGE,raw,(ImageFrame('frame',encode_rgba_png(width,width,pixels),width,width),),pixels)

    def encode(self,document,replacements,config):
        source=self.decode(document.raw,config)
        if source!=document or source.state!=document.state or not isinstance(replacements,Mapping) or replacements.keys()-{'frame'}:
            raise GameAssetError('snapshot','The icon snapshot or frame key differs.')
        if not replacements:
            return source.raw
        width,height,rgba=decode_png_rgba(replacements['frame'])
        size,rows=positions(source.raw)
        if (width,height)!=(size,size):
            raise GameAssetError('geometry','Keep the original icon dimensions.')
        edited=bytearray(source.raw)
        for index,(offset,visible) in enumerate(rows):
            rgba_at=index*4
            if visible:
                if rgba[rgba_at+3]!=255:
                    raise GameAssetError('alpha','Keep the original Windows icon AND mask.')
                edited[offset:offset+3]=rgba[rgba_at:rgba_at+3][::-1]
            elif rgba[rgba_at:rgba_at+4]!=source.state[rgba_at:rgba_at+4]:
                raise GameAssetError('alpha','Keep all masked icon pixels unchanged.')
        return bytes(edited)


def fingerprint(raw):
    normalized=bytearray(raw)
    for start,size,width in SLOTS:
        native=raw[start:start+size]
        edge,rows=positions(native)
        if width!=edge:
            raise GameAssetError('geometry','The exact resource dimensions differ.')
        for at,visible in rows:
            if visible:
                normalized[start+at:start+at+3]=bytes(3)
    return sha256(normalized).hexdigest()


def data(source):
    if source.seek(0,2)!=SIZE:
        raise GameAssetError('edition','The exact LUNARiA executable size differs.')
    source.seek(0)
    raw=b''.join(source.read(min(1024**2,SIZE-offset)) for offset in range(0,SIZE,1024**2))
    if len(raw)!=SIZE:
        raise GameAssetError('bounds','The launcher is truncated.')
    return raw


class ShellIcons:
    api_version=1
    version='1.0.0'
    codec_id=ARCHIVE
    can_write=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or config!=ARCHIVE_CONFIG:
            raise GameAssetError('config','Select the exact LUNARiA shell resources.')

    def inspect(self,source,config):
        self.validate_config(config)
        raw=data(source)
        if fingerprint(raw)!=IMMUTABLE:
            raise GameAssetError('edition','LUNARiA resources outside editable RGB differ.')
        members=tuple(ArchiveMember(str(n),f'ICON/{n}/1041',slot[1],slot)
                      for n,slot in enumerate(SLOTS,1))
        return ArchiveIndex(ARCHIVE,members,sha256(raw).hexdigest())

    def read_member(self,source,index,key,output,config):
        self.validate_config(config)
        member=index.member(key)
        if index.codec_id!=ARCHIVE or not key.isdecimal() or not 1<=int(key)<=len(SLOTS) or member.state!=SLOTS[int(key)-1]:
            raise GameAssetError('snapshot','The exact LUNARiA icon resource is absent.')
        raw=data(source)
        if sha256(raw).hexdigest()!=index.state:
            raise GameAssetError('snapshot','The inspected LUNARiA executable changed.')
        start,size,_=member.state
        output.write(raw[start:start+size])

    def rebuild(self,source,index,replacements,output,config):
        current=self.inspect(source,config)
        if current!=index or current.state!=index.state or current.state!=STOCK:
            raise GameAssetError('snapshot','Edits require the exact original LUNARiA executable.')
        if not isinstance(replacements,Mapping) or replacements.keys()-{member.key for member in current.members}:
            raise GameAssetError('scope','Only the eight admitted icon resources may be edited.')
        raw=bytearray(data(source))
        for member in current.members:
            if member.key not in replacements:
                continue
            start,size,_=member.state
            item=replacements[member.key]
            if item.seek(0,2)!=size:
                raise GameAssetError('geometry','Keep the exact LUNARiA icon resource size.')
            item.seek(0)
            replacement=item.read(size)
            if len(replacement)!=size:
                raise GameAssetError('bounds','The LUNARiA icon resource is truncated.')
            raw[start:start+size]=replacement
        if fingerprint(bytes(raw))!=IMMUTABLE:
            raise GameAssetError('scope','The edit changed the decoder layout or a masked pixel.')
        for offset in range(0,len(raw),1024**2):
            output.write(raw[offset:offset+1024**2])
