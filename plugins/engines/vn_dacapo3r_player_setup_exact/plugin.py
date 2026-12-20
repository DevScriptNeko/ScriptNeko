# SPDX-License-Identifier: GPL-3.0-only
"""Exact 542290 Windows player resources. No executable code is loaded."""
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from .contract import CONTRACT

ARCHIVE='vn_dacapo3r_player_setup_exact:stock-pe-shell-resources'
FORMAT='vn_dacapo3r_player_setup_exact:fixed-shell-caption'
VARIANT='dacapo3r-exact-pe32-shell-1'
RESOURCES=CONTRACT['resources']
CAPTIONS={row['id']:row for row in RESOURCES if row['kind']=='caption'}
SIZE=18200576
STOCK='c6b3cf207789b459247f5ae80df7788a7eca4df49bca334e85241b209058e9d3'
CHUNK=1024**2

def require(test):
    if not test:
        raise GameAssetError('edition','Use the exact original Windows Steam player for Da Capo III R')

def text(value):
    if type(value) is not str or not value.strip() or not value.isprintable() or value.endswith(' '):
        raise FormatError('literal','Use printable text without trailing spaces')
    return value

def captions(raw,row):
    if type(raw) is not bytes or len(raw)!=row['size']:
        raise FormatError('edition','Windows template size differs')
    fixed=bytearray(raw)
    units=[]
    for key,start,end in row['fields']:
        try:
            label=text(raw[start:end].decode('utf-16le').rstrip(' '))
        except UnicodeDecodeError as error:
            raise FormatError('literal','Invalid Windows caption') from error
        units.append(Unit(key,label,order=len(units)))
        fixed[start:end]=bytes(end-start)
    if sha256(fixed).hexdigest()!=row['fixed_sha256']:
        raise FormatError('edition','Windows template layout or placeholder changed')
    return tuple(units)

def validate_executable(data):
    require(type(data) is bytes and len(data)==SIZE)
    fixed=bytearray(data)
    for row in RESOURCES:
        base=row['offset']
        if row['kind']=='caption':
            captions(data[base:base+row['size']],row)
            for _,start,end in row['fields']:
                fixed[base+start:base+end]=bytes(end-start)
        else:
            start,end=row['allowed']
            for channel in range(3):
                fixed[base+start+channel:base+end:4]=bytes((end-start)//4)
    require(sha256(fixed).hexdigest()==CONTRACT['immutable_sha256'])

def read_all(source):
    start=source.tell()
    try:
        source.seek(0)
        data=bytearray()
        while len(data)<=SIZE:
            chunk=source.read(min(CHUNK,SIZE+1-len(data)))
            if not chunk:
                break
            data.extend(chunk)
        require(len(data)==SIZE)
        return bytes(data)
    finally:
        source.seek(start)

class SetupArchive:
    codec_id=ARCHIVE
    version='1.0.0'
    api_version=1
    can_write=True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)=={'variant':VARIANT})

    def snapshot(self,data,config):
        self.validate_config(config)
        validate_executable(data)
        members=tuple(ArchiveMember(row['key'],row['name'],row['size'],(row['offset'],row['size'])) for row in RESOURCES)
        return ArchiveIndex(self.codec_id,members,sha256(data).hexdigest())

    def inspect(self,source,config):
        return self.snapshot(read_all(source),config)

    def read_member(self,source,index,key,output,config):
        data=read_all(source)
        require(output is not source and self.snapshot(data,config)==index and output.tell()==0)
        offset,size=index.member(key).state
        require(output.write(data[offset:offset+size])==size)

    def rebuild(self,source,index,replacements,output,config):
        data=read_all(source)
        require(output is not source and self.snapshot(data,config)==index and index.state==STOCK and output.tell()==0)
        require(isinstance(replacements,Mapping) and set(replacements)<={m.key for m in index.members})
        revised=bytearray(data)
        for key,stream in replacements.items():
            offset,size=index.member(key).state
            position=stream.tell()
            try:
                stream.seek(0)
                new=stream.read(size+1)
            finally:
                stream.seek(position)
            require(len(new)==size)
            revised[offset:offset+size]=new
        result=bytes(revised)
        validate_executable(result)
        for position in range(0,SIZE,CHUNK):
            chunk=result[position:position+CHUNK]
            require(output.write(chunk)==len(chunk))

def select(config):
    if (not isinstance(config,Mapping) or set(config)!={'variant','template'} or config['variant']!=VARIANT
            or type(config['template']) is not int or config['template'] not in CAPTIONS):
        raise FormatError('config','Select an exact Windows setup template')
    return CAPTIONS[config['template']]

class SetupCaption:
    format_id=FORMAT
    version='1.0.0'
    api_version=1

    @staticmethod
    def validate_config(config):
        select(config)

    def parse(self,raw,config):
        row=select(config)
        return Document(FORMAT,raw,captions(raw,row),row['fixed_sha256'])

    def render(self,document,translations,config):
        previous=self.parse(document.raw,config)
        if previous!=document or not isinstance(translations,Mapping) or set(translations)-{u.key for u in previous.units}:
            raise FormatError('snapshot','Unexpected Windows captions')
        raw=bytearray(document.raw)
        for key,start,end in select(config)['fields']:
            if key not in translations:
                continue
            encoded=text(translations[key]).encode('utf-16le')
            if len(encoded)>end-start:
                raise FormatError('limit',f'This Windows label allows {(end-start)//2} UTF-16 units')
            raw[start:end]=encoded+b' \0'*((end-start-len(encoded))//2)
        revised=bytes(raw)
        for unit in self.parse(revised,config).units:
            if unit.key in translations and translations[unit.key]!=unit.source:
                raise FormatError('verify','Fresh Windows caption readback differs')
        return revised

def setup(context):
    context.register_archive_codec(SetupArchive())
    context.register_format(SetupCaption())

