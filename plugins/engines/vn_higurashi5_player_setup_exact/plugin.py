# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-extent Ch.5 Windows setup captions and icon colors."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .contract import CONTRACT


PROVIDER='vn_higurashi5_player_setup_exact'
OWNER='profile_higurashi5_player_setup_exact'
ARCHIVE=f'{PROVIDER}:stock-pe-shell-resources'
FORMAT=f'{PROVIDER}:fixed-shell-caption'
VARIANT='higurashi5-exact-pe32-shell-1'
VERSION='1.0.0'
PROFILE=f'{OWNER}:windows-577480-player-setup-and-icons',VERSION
FILENAME='HigurashiEp05.exe'
STOCK='38a8d159a3e33afc47a84662db2e1b6ecc1f5920d56197e1bc83b40584869775'
SIZE=18_041_344
CHUNK=1024**2
RESOURCES=CONTRACT['resources']
CAPTIONS={row['id']:row for row in RESOURCES if row['kind']=='caption'}


def sha(raw):
    return sha256(raw).hexdigest()


def expect(condition,code='edition',message='Unexpected exact Ch.5 player resource layout'):
    if not condition:
        raise GameAssetError(code,message)


def read_all(source):
    previous=source.tell()
    try:
        source.seek(0)
        data=bytearray()
        while chunk:=source.read(min(CHUNK,SIZE+1-len(data))):
            data.extend(chunk)
            expect(len(data)<=SIZE,'bounds')
        expect(len(data)==SIZE,'bounds')
        return bytes(data)
    finally:
        source.seek(previous)


def field(raw,row):
    a,b=row['allowed']
    try:
        label=raw[a:b].decode('utf-16le')
    except UnicodeDecodeError as error:
        raise FormatError('literal','Invalid UTF-16 in a Windows player caption') from error
    if not label.strip() or not label.isprintable() or '\uffff' in label or '\0' in label:
        raise FormatError('literal','Enter printable text within the original Windows caption width')
    return label


def restore_ranges(data):
    normalized=bytearray(data)
    for row in RESOURCES:
        offset=row['offset']
        a,b=row['allowed']
        start,stop=offset+a,offset+b
        if row['kind']=='caption':
            field(data[offset:offset+row['size']],row)
            normalized[start:stop]=bytes(stop-start)
        else:
            for channel in range(3):
                normalized[start+channel:stop:4]=bytes((stop-start)//4)
    return sha(normalized)


def validate_executable(data):
    expect(type(data) is bytes and len(data)==SIZE and restore_ranges(data)==CONTRACT['immutable_sha256'],
           'edition','Bytes outside the five selected UTF-16 captions and nine icon RGB fields changed')


class SetupArchive:
    codec_id=ARCHIVE
    api_version=1
    version=VERSION
    can_write=True

    @staticmethod
    def validate_config(config):
        expect(isinstance(config,Mapping) and dict(config)=={'variant':VARIANT},'config')

    def snapshot(self,data,config):
        self.validate_config(config)
        validate_executable(data)
        members=tuple(ArchiveMember(row['key'],row['name'],row['size'],(row['offset'],row['size'])) for row in RESOURCES)
        return ArchiveIndex(self.codec_id,members,sha(data))

    def inspect(self,source,config):
        return self.snapshot(read_all(source),config)

    def read_member(self,source,index,key,output,config):
        data=read_all(source)
        expect(self.snapshot(data,config)==index and output.tell()==0,'snapshot')
        offset,size=index.member(key).state
        output.write(data[offset:offset+size])

    def rebuild(self,source,index,replacements,output,config):
        data=read_all(source)
        expect(sha(data)==STOCK and self.snapshot(data,config)==index and output.tell()==0,'edition')
        expect(isinstance(replacements,Mapping) and replacements.keys()<={a.key for a in index.members},'snapshot')
        patched=bytearray(data)
        for key,stream in replacements.items():
            offset,size=index.member(key).state
            previous=stream.tell()
            stream.seek(0)
            replacement=stream.read(size+1)
            stream.seek(previous)
            expect(len(replacement)==size,'bounds')
            patched[offset:offset+size]=replacement
        result=bytes(patched)
        validate_executable(result)
        for offset in range(0,len(result),CHUNK):
            output.write(result[offset:offset+CHUNK])


def option(config):
    if (not isinstance(config,Mapping) or set(config)!={'variant','template'} or config['variant']!=VARIANT
            or config['template'] not in CAPTIONS):
        raise FormatError('config','Select an exact Ch.5 Windows player caption')
    return CAPTIONS[config['template']]


class SetupCaption:
    format_id=FORMAT
    api_version=1
    version=VERSION

    @staticmethod
    def validate_config(config):
        option(config)

    def parse(self,raw,config):
        row=option(config)
        start,end=row['allowed']
        if type(raw) is not bytes or len(raw)!=row['size'] or sha(raw[:start]+raw[end:])!=row['fixed_sha256']:
            raise FormatError('edition','The Windows player template changed outside its editable field')
        return Document(FORMAT,raw,(Unit('caption',field(raw,row)),),row['fixed_sha256'])

    def render(self,document,translations,config):
        actual=self.parse(document.raw,config)
        if actual!=document or not isinstance(translations,Mapping) or translations.keys()-{'caption'}:
            raise FormatError('snapshot','The exact player caption snapshot changed')
        if not translations:
            return actual.raw
        label=translations['caption']
        if not isinstance(label,str) or not label.strip() or not label.isprintable() or '\uffff' in label:
            raise FormatError('literal','Enter printable text within the original Windows caption width')
        try:
            text=label.encode('utf-16le')
        except UnicodeEncodeError as error:
            raise FormatError('literal','Invalid UTF-16 in the translated caption') from error
        start,end=option(config)['allowed']
        if end-start!=len(text):
            raise FormatError('limit','This Windows caption requires the exact original count of UTF-16 units')
        revised=actual.raw[:start]+text+actual.raw[end:]
        if self.parse(revised,config).units[0].source!=label:
            raise FormatError('verify','Fresh Windows caption readback differs')
        return revised


def setup(context):
    context.register_archive_codec(SetupArchive())
    context.register_format(SetupCaption())
