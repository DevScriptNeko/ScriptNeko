# SPDX-License-Identifier: GPL-3.0-only
"""One qualified PNG representation inside the native DR2 eight-block ICNS."""

from collections.abc import Mapping
from struct import Struct

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .direct_icons import Snapshot, png_parts, png_pixels, png_replace, require


MEMBER = 'Dr2/data/all/icon/DR2.icns'
TARGET = b'ic10'
KEY = 'ic10-1024'
HEADER = Struct('>4sI')
PNG_SHAPES = {tag:(size,size,4,(b'sRGB',b'pHYs'))
              for tag,size in ((b'ic07',128),(b'ic08',256),(b'ic09',512),(TARGET,1024))}
LEGACY_SIZES = {b'il32':1563,b'is32':612,b'l8mk':1032,b's8mk':264}
ORDER = (*PNG_SHAPES,*LEGACY_SIZES)


def blocks(raw):
    require(type(raw) is bytes and HEADER.size<=len(raw)<=8*1024**2
            and HEADER.unpack_from(raw)==(b'icns',len(raw)),
            'variant','DR2 ICNS must have its exact bounded family header')
    cursor = HEADER.size
    result = {}
    for tag in ORDER:
        require(cursor+HEADER.size<=len(raw),'variant','Truncated DR2 ICNS family block')
        actual,size = HEADER.unpack_from(raw,cursor)
        require(actual==tag and HEADER.size<size<=len(raw)-cursor,
                'variant','Unexpected DR2 ICNS family block identity or extent')
        stop = cursor+size
        block = raw[cursor:stop]
        if tag in PNG_SHAPES:
            png_parts(block[HEADER.size:],PNG_SHAPES[tag])
        else:
            require(size==LEGACY_SIZES[tag],'variant','Unexpected legacy DR2 ICNS bitmap or mask extent')
        result[tag] = block
        cursor = stop
    require(cursor==len(raw),'variant','Unexpected bytes following the eight DR2 ICNS family blocks')
    return result


class Danganronpa2DirectIcns:
    api_version = 1
    codec_id = 'vn_agar:dr2-direct-icns'
    version = '1.0.0'
    parallel_decode = True
    can_write = True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)=={'member':MEMBER,'representation':'ic10'},
                'config','Select the exact DR2 ICNS member and ic10 representation')

    def decode(self,raw,config):
        self.validate_config(config)
        target = blocks(raw)[TARGET][HEADER.size:]
        shape = PNG_SHAPES[TARGET]
        width,height,*_ = shape
        frames = (ImageFrame(KEY,encode_rgba_png(width,height,png_pixels(target,shape)),width,height),)
        return ImageDocument(self.codec_id,raw,frames,state=Snapshot(MEMBER,raw,frames))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id==self.codec_id
                and type(document.state) is Snapshot and isinstance(replacements,Mapping),
                'contract','Expected an original DR2 ICNS document')
        snapshot = document.state
        require(snapshot.member==MEMBER and snapshot.raw==document.raw and snapshot.frames==document.frames,
                'contract','DR2 ICNS document no longer matches its native snapshot')
        if not replacements:
            return document.raw
        require(set(replacements)=={KEY},'unknown_frame','Only the DR2 ic10 PNG is an editable representation')
        width,height,rgba = decode_png_rgba(replacements[KEY])
        shape = PNG_SHAPES[TARGET]
        require((width,height)==shape[:2],'dimensions','DR2 ic10 PNG must keep its original dimensions')
        before = decode_png_rgba(document.frames[0].png)[2]
        require(before[3::4]==rgba[3::4],'nonrepresentable','DR2 ic10 PNG edits must preserve the original alpha plane')
        if before==rgba:
            return document.raw
        family = blocks(document.raw)
        edited = png_replace(family[TARGET][HEADER.size:],shape,before,rgba)
        family[TARGET] = HEADER.pack(TARGET,HEADER.size+len(edited))+edited
        body = b''.join(family.values())
        return HEADER.pack(b'icns',HEADER.size+len(body))+body
