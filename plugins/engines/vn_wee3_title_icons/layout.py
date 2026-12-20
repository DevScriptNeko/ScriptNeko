# SPDX-License-Identifier: GPL-3.0-only
"""Resource-only bindings for two exact unsigned WEE3 Windows launchers."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive, State
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


ARCHIVE='vn_wee3_title_icons:exact-title-icon-archive'
IMAGE='vn_wee3_title_icons:title-icon-rgb24'
FAMILY='profile_wee3_title_icons'
IMAGE_CONFIG={'variant':'wee3-exact-24px-24bpp-and-mask'}
HEADER24=(40,24,48,1,24,0,1824,0,0,0,0)
PIXELS24, MASK24, EDGE24=40,1768,24


@dataclass(frozen=True)
class Icon:
    offset: int
    size: int
    width: int
    bits: int = 32

    def pixels(self):
        return self.offset+40,self.width*self.width*(self.bits//8)


@dataclass(frozen=True)
class Edition:
    title: str
    carrier: str
    size: int
    stock: str
    normalized: str
    checksum: int
    code: tuple
    language: int
    icons: tuple

    @property
    def profile(self):
        return f'{FAMILY}:windows-steam-527190-{self.title}-shell-icons','1.0.0'

    def member(self,identity):
        return f'ICON/{identity}/{self.language}'

    def ranges(self):
        return tuple(sorted(((self.checksum,4),*(icon.pixels() for icon in self.icons))))


EDITIONS=(
    Edition('original','wee03.eXe',3499008,
        '2065626400fde7c456fd23f533daf43a7c0ba439cabea691ee885054d1edef38',
        'a955a6ea2fb3ca27bc35033f22d0f4f4a255d983518ffff34267e0b9113c6a6d',
        600,(1536,2780160),1041,(Icon(3369052,1128,16),Icon(3370180,1864,24,24),
                                Icon(3372044,4264,32),Icon(3376308,9640,48))),
    Edition('hd','WEE3 HD/WEE3.exe',650752,
        'ebd0a2a099f805de5995d697a6b0aa01c7ce04de50244e33ae80da22a179d54f',
        'e6a0de14ac3144d687f0a7706577ff538305af36c51c917a130dfed35271383f',
        360,(1024,40960),1033,(Icon(83632,1128,16),Icon(84760,2440,24),Icon(87200,4264,32),
            Icon(91464,9640,48),Icon(101104,16936,64),Icon(118040,38056,96),
            Icon(156096,67624,128),Icon(223720,152104,192),Icon(375824,270376,256))),
)
BY_PROFILE={edition.profile:edition for edition in EDITIONS}


def fixed_layout(data,edition):
    if type(data) is not bytes or len(data)!=edition.size:
        raise GameAssetError('variant','The selected WEE3 launcher has a different size')
    frozen=bytearray(data)
    frozen[edition.checksum:edition.checksum+4]=bytes(4)
    for icon in edition.icons:
        start,length=icon.pixels()
        stride=icon.bits//8
        clear=bytes(length//stride)
        for channel in range(3):
            frozen[start+channel:start+length:stride]=clear
    if sha256(frozen).hexdigest()!=edition.normalized:
        raise GameAssetError('variant','The WEE3 launcher differs outside its editable RGB planes')
    return State(sha256(data).digest(),edition.size,edition.checksum,*edition.code,
                 tuple((edition.member(identity),icon.offset,icon.size,3)
                       for identity,icon in enumerate(edition.icons,1)))


class WeeTitleIconArchive(PEPictureArchive):
    codec_id=ARCHIVE

    def __init__(self,edition):
        self.edition=edition

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!={'edition':self.edition.title}:
            raise GameAssetError('config','Select the exact WEE3 launcher edition')

    def parse(self,data):
        return fixed_layout(data,self.edition)

    def stock_bytes(self,source):
        position=source.tell()
        try:
            source.seek(0)
            return source.read(self.edition.size+1)
        finally:
            source.seek(position)

    def inspect(self,source,config):
        self.validate_config(config)
        state=self.parse(self.stock_bytes(source))
        members=tuple(ArchiveMember(f'member-{i:06d}',name,size,(offset,size))
                      for i,(name,offset,size,_) in enumerate(state.members))
        return ArchiveIndex(self.codec_id,members,state)

    def _verified(self,source,index,config):
        self.validate_config(config)
        data=self.stock_bytes(source)
        if type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or self.parse(data)!=index.state:
            raise GameAssetError('snapshot','WEE3 launcher or resource index changed')
        return data


class WeeArchiveCodec:
    """Select one of two known resource layouts before using standard PE I/O."""

    api_version,codec_id,version,can_write=1,ARCHIVE,'1.0.0',True

    @staticmethod
    def bound(config):
        if isinstance(config,Mapping) and set(config)=={'edition'}:
            for edition in EDITIONS:
                if config['edition']==edition.title:
                    return WeeTitleIconArchive(edition)
        raise GameAssetError('config','Select the exact WEE3 launcher edition')

    def validate_config(self,config):
        self.bound(config)

    def inspect(self,source,config):
        return self.bound(config).inspect(source,config)

    def read_member(self,source,index,key,output,config):
        return self.bound(config).read_member(source,index,key,output,config)

    def rebuild(self,source,index,replacements,output,config):
        return self.bound(config).rebuild(source,index,replacements,output,config)


def legacy_pixels(raw):
    if type(raw) is not bytes or len(raw)!=1864 or unpack_from('<IiiHHIIiiII',raw)!=HEADER24:
        raise GameAssetError('geometry','Expected the exact 24×24 WEE3 original shell DIB')
    rgba=bytearray()
    for y in reversed(range(EDGE24)):
        row=PIXELS24+y*EDGE24*3
        for x in range(EDGE24):
            blue,green,red=raw[row+x*3:row+x*3+3]
            alpha=0 if raw[MASK24+y*4+x//8] & (0x80>>(x%8)) else 255
            rgba.extend((red,green,blue,alpha))
    return bytes(rgba)


class WeeLegacyIcon24:
    api_version,version,codec_id,can_write=1,'1.0.0',IMAGE,True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=IMAGE_CONFIG:
            raise GameAssetError('config','Use the exact original 24×24 WEE3 icon')

    def decode(self,raw,config):
        self.validate_config(config)
        pixels=legacy_pixels(raw)
        frame=ImageFrame('frame',encode_rgba_png(EDGE24,EDGE24,pixels),EDGE24,EDGE24)
        return ImageDocument(self.codec_id,raw,(frame,),state=pixels)

    def encode(self,document,replacements,config):
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping) or set(replacements)-{'frame'}:
            raise GameAssetError('contract','Use the original WEE3 icon and frame')
        original=self.decode(document.raw,config)
        if original!=document or original.state!=document.state:
            raise GameAssetError('snapshot','WEE3 icon snapshot changed')
        if not replacements:
            return original.raw
        width,height,pixels=decode_png_rgba(replacements['frame'])
        if (width,height)!=(EDGE24,EDGE24):
            raise GameAssetError('geometry','Keep the original 24×24 dimensions')
        if pixels[3::4]!=original.state[3::4]:
            raise GameAssetError('alpha','Keep the original Windows AND mask')
        modified=bytearray(original.raw)
        for ordinal in range(EDGE24*EDGE24):
            y,x=divmod(ordinal,EDGE24)
            source=4*ordinal
            target=PIXELS24+((EDGE24-1-y)*EDGE24+x)*3
            red,green,blue=pixels[source:source+3]
            modified[target:target+3]=bytes((blue,green,red))
        after=bytes(modified)
        if legacy_pixels(after)!=pixels or after[MASK24:]!=original.raw[MASK24:]:
            raise GameAssetError('verify','Native RGB or mask changed unexpectedly')
        return after
