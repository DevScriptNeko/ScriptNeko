# SPDX-License-Identifier: GPL-3.0-only
"""Expose one proven padded alpha asset and retain both native duplicate ARC20 entries."""

from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .archive import _same_file, _size
from .cbg2_alpha import write_alpha
from .wonderful import ImageArc
from .wonderful_cbg2 import native


ARCHIVE_ID = 'vn_bgi:wonderful-padded-alpha-arc'
IMAGE_ID = 'vn_bgi:wonderful-padded-alpha'
CONFIG = {'variant':'wonderful-steam-658620-padded-ev8010-fall'}
MEMBER = 'ev8010_fall'
SELECTED = 'member-000079'
COUNT = 173
DIRECTORY = COUNT*128
ARCHIVE_HEADER = 16+DIRECTORY
ORIGINAL_NAME = b'mask_yuki1'.ljust(96,b'\0')
INDEX_NAME = b'__wonderful_readonly_slot_124'.ljust(96,b'\0')
DUPLICATE_SHA = 'b7e7d60a216fd96a79fb6ee465bad9c1a1710dadb06a1bf97793a3b442835373'
COLOUR_TAIL = 6723
COLOUR_SHA = 'd698d3c31433b6375dda26ecac330aafb9a5e158b5ba4a5f51f8c28bef533a18'
VISIBLE = (90,102)
PADDED = (96,104)


def require(condition,detail):
    if not condition:
        raise GameAssetError('variant',detail)


def colour(raw):
    require(type(raw) is bytes and len(raw)>=COLOUR_TAIL+4 and unpack_from('<HHI',raw,16)==(*VISIBLE,32)
            and sha256(raw[:COLOUR_TAIL]).hexdigest()==COLOUR_SHA,
            'Expected the exact local CBG2 colour stream and padded geometry')


def padded(raw):
    colour(raw)
    width,height,rgba=native(raw,padded=True)
    require((width,height)==PADDED,'Unexpected CBG2 coded dimensions')
    return rgba


def crop(pixels):
    width,height=VISIBLE
    stride=PADDED[0]*4
    return b''.join(pixels[y*stride:y*stride+width*4] for y in range(height))


def padded_alpha(pixels):
    width,height=VISIBLE
    stride=PADDED[0]
    alpha=pixels[3::4]
    return b''.join(alpha[y*stride+width:(y+1)*stride] for y in range(height))+alpha[height*stride:]


class PaddedAlpha:
    api_version=1
    version='1.0.0'
    codec_id=IMAGE_ID
    can_write=True
    parallel_decode=True

    @staticmethod
    def validate_config(config):
        require(dict(config)==CONFIG,'Select the verified Wonderful CBG2 padded alpha route')

    def decode(self,raw,config):
        self.validate_config(config)
        width,height=VISIBLE
        frame=ImageFrame('image',encode_rgba_png(width,height,crop(padded(raw))),width,height)
        return ImageDocument(self.codec_id,raw,(frame,))

    def encode(self,doc,replacements,config):
        self.validate_config(config)
        require(type(doc) is ImageDocument and doc.codec_id==self.codec_id
                and isinstance(replacements,Mapping) and set(replacements)<={'image'},'Invalid padded CBG2 snapshot')
        current=padded(doc.raw)
        if not replacements:
            return doc.raw
        width,height,target=decode_png_rgba(replacements['image'])
        original=crop(current)
        require((width,height)==VISIBLE and all(original[c::4]==target[c::4] for c in range(3)),
                'Only alpha in the visible Wonderful CBG2 rectangle can change')
        if target==original:
            return doc.raw
        stride=PADDED[0]
        alpha=bytearray(current[3::4])
        for y in range(height):
            alpha[y*stride:y*stride+width]=target[(y*width*4)+3:(y+1)*width*4:4]
        result=doc.raw[:COLOUR_TAIL]+write_alpha(bytes(alpha),lambda:None)
        fresh=padded(result)
        require(crop(fresh)==target and padded_alpha(fresh)==padded_alpha(current),
                'Native readback did not reproduce the exact visible and padded alpha samples')
        return result


class _NativeDirectoryOutput:
    def __init__(self,output):
        self.output=output
        self.first=True

    def write(self,block):
        # ARC20 emits a whole rebuilt directory first only when a member
        # changes. A no-op streams the original bytes in bounded blocks.
        if self.first and len(block)==ARCHIVE_HEADER:
            name=16+124*128
            require(block[name:name+96]==INDEX_NAME,'The native duplicate layout changed during rebuild')
            block=block[:name]+ORIGINAL_NAME+block[name+96:]
        self.first=False
        return self.output.write(block)


class PreservedCollisionArc(ImageArc):
    codec_id=ARCHIVE_ID

    def _read(self,source,offset,size):
        raw=super()._read(source,offset,size)
        if offset==16 and size==DIRECTORY:
            first,second=123*128,124*128
            require(raw[first:first+96]==raw[second:second+96]==ORIGINAL_NAME,
                    'Both original duplicate names must occupy their exact native positions')
            return raw[:second]+INDEX_NAME+raw[second+96:]
        return raw

    def inspect(self,source,config):
        index=super().inspect(source,config)
        require(len(index.members)==COUNT and index.members[79].name==MEMBER,
                'The original ARC20 index does not match the admitted stock layout')
        for ordinal in (123,124):
            member=index.members[ordinal]
            raw=super()._read(source,member.state.offset,member.size)
            require(sha256(raw).hexdigest()==DUPLICATE_SHA,'A retained duplicate ARC20 member changed')
        return index

    def rebuild(self,source,index,replacements,output,config):
        require(isinstance(replacements,Mapping) and set(replacements)<={SELECTED}
                and not _same_file(source,output),'Only the approved non-duplicate image may be rebuilt')
        if replacements:
            original=self._checked(source,index,config).members[79]
            old=self._read(source,original.state.offset,original.size)
            replacement=replacements[SELECTED]
            require(not _same_file(replacement,output) and 0<_size(replacement)<=128*1024,
                    'Unexpected padded CBG2 replacement stream')
            raw=self._read(replacement,0,_size(replacement))
            old_rgba,new_rgba=padded(old),padded(raw)
            require(padded_alpha(old_rgba)==padded_alpha(new_rgba),'CBG2 padding alpha changed')
        return super().rebuild(source,index,replacements,_NativeDirectoryOutput(output),config)
