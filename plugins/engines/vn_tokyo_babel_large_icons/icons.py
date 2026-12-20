# SPDX-License-Identifier: GPL-3.0-only
"""Optional SDK archive and image codecs for Tokyo Babel's 48 and 256px icons."""

from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO
from struct import pack,pack_into
from zlib import crc32

from PIL import Image
from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive,checksum
from scriptneko.sdk import encode_dib24_icon
from scriptneko.sdk import ArchiveIndex,ArchiveMember,ImageDocument,ImageFrame,GameAssetError,decode_png_rgba,encode_rgba_png

from . import large_launcher_icon_shape as shape


PROVIDER = 'vn_tokyo_babel_large_icons'
OWNER = 'profile_tokyo_babel_large_icons'
PROFILE = f'{OWNER}:windows-steam-443380-48-and-256-shell-icons','1.0.0'
ARCHIVE = f'{PROVIDER}:unsigned-fixed-resource-layout'
IMAGE = f'{PROVIDER}:bounded-native-icon'
VARIANT = 'tokyo-babel-neutral-48-256-icons-v1'
PNG, DIB = 'tokyo-babel-rgba-256-slot','tokyo-babel-rgb24-48-slot'
DESCRIPTION = ('Manual stock-only option for the 48px DIB and 256px PNG resources. '
               'The PNG must fit the original resource capacity and the original transparency is fixed. '
               'Restore the original launcher before switching from a patch that changed tokyobabel.exe.')


def packed_png(pixels):
    limit = shape.PNG[2]
    with Image.frombytes('RGBA',(256,256),pixels) as image:
        for options in ({'compress_level':9},{'optimize':True},{'compress_level':8},{'compress_level':7}):
            stream = BytesIO()
            image.save(stream,format='PNG',**options)
            raw = stream.getvalue()
            space = limit-len(raw)
            if space==0 or space>=12:
                if space:
                    body = shape.PAD+bytes(space-12)
                    chunk = pack('>I',space-12)+body+pack('>I',crc32(body))
                    raw = raw[:-12]+chunk+raw[-12:]
                shape.require(shape.png_pixels(raw)==pixels,'verify','Tokyo Babel PNG edit must reopen losslessly')
                return raw
    raise GameAssetError('limit','The edited 256px PNG cannot fit the original Tokyo Babel resource capacity')


class LargeLauncherImage:
    codec_id = IMAGE
    version = PROFILE[1]
    api_version = 1
    can_write = True

    @staticmethod
    def validate_config(config):
        shape.require(isinstance(config,Mapping) and set(config)=={'variant'} and config['variant'] in (PNG,DIB),
                      'config','Choose the Tokyo Babel 48px DIB or 256px PNG resource')

    def decode(self,raw,config):
        self.validate_config(config)
        is_png = config['variant']==PNG
        width = 256 if is_png else 48
        pixels = shape.png_pixels(raw) if is_png else shape.dib_pixels(raw)
        return ImageDocument(self.codec_id,raw,(ImageFrame('frame',encode_rgba_png(width,width,pixels),width,width),))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        shape.require(type(document) is ImageDocument and isinstance(replacements,Mapping) and set(replacements)<={'frame'},
                      'contract','Expected only the original Tokyo Babel icon frame')
        before = self.decode(document.raw,config)
        shape.require(document==before,'snapshot','The Tokyo Babel icon snapshot differs')
        if 'frame' not in replacements:
            return before.raw
        width,height,pixels = decode_png_rgba(replacements['frame'])
        original_width,original_height,original_pixels = decode_png_rgba(before.frames[0].png)
        shape.require((width,height)==(original_width,original_height),'geometry','Keep the original Tokyo Babel icon dimensions')
        shape.require(pixels[3::4]==original_pixels[3::4],'alpha','Keep the original Tokyo Babel icon alpha and AND mask')
        if pixels==original_pixels:
            return before.raw
        return packed_png(pixels) if config['variant']==PNG else encode_dib24_icon(before.raw, 48, pixels)


class LargeLauncherArchive(PEPictureArchive):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        shape.require(isinstance(config,Mapping) and dict(config)=={'variant':VARIANT},
                      'config','Choose the exact Tokyo Babel 48px and 256px icon resources')

    def parse(self,data):
        evidence = shape.pe_layout(data)
        names = {slot[0] for slot in shape.SLOTS}
        return replace(evidence,members=tuple(row for row in evidence.members if row[0] in names))

    @staticmethod
    def capture(source):
        at = source.tell()
        try:
            source.seek(0)
            return source.read(shape.SOURCE_SIZE+1)
        finally:
            source.seek(at)

    def inspect(self,source,config):
        self.validate_config(config)
        evidence = self.parse(self.capture(source))
        members = tuple(ArchiveMember(f'member-{n:06d}',name,size,(offset,size))
                        for n,(name,offset,size,_) in enumerate(evidence.members))
        return ArchiveIndex(self.codec_id,members,evidence)

    def _verified(self,source,index,config):
        fresh = self.inspect(source,config)
        shape.require(type(index) is ArchiveIndex and fresh==index,'snapshot','The Tokyo Babel resource snapshot differs')
        stock = self.capture(source)
        shape.require(shape.pe_layout(stock).digest==fresh.state.digest,'snapshot','Tokyo Babel launcher bytes changed during capture')
        return stock

    def rebuild(self,source,index,replacements,output,config):
        data = self._verified(source,index,config)
        shape.require(index.state.digest.hex()==shape.STOCK,'lineage','Restore the exact stock Tokyo Babel launcher first')
        shape.require(isinstance(replacements,Mapping) and len(replacements)<=len(index.members) and output is not source
                      and output.tell()==0,'stream','Use a separate empty output for the original Tokyo Babel launcher')
        revised = bytearray(data)
        for key,stream in replacements.items():
            name,offset,count,_ = index.state.members[self._ordinal(index,key)]
            shape.require(stream is not source and stream is not output,'stream','Use independent icon replacement streams')
            at = stream.tell()
            try:
                stream.seek(0)
                raw = stream.read(count+1)
            finally:
                stream.seek(at)
            expected = shape.PNG if name==shape.PNG[0] else shape.DIB
            probe = shape.png_pixels if expected==shape.PNG else shape.dib_pixels
            probe(raw)
            revised[offset:offset+count] = raw
        if revised!=data:
            pack_into('<I',revised,shape.CHECKSUM,checksum(revised,shape.CHECKSUM))
            self.parse(bytes(revised))
        output.write(revised)


def setup(context):
    context.register_archive_codec(LargeLauncherArchive())
    context.register_image_codec(LargeLauncherImage())
