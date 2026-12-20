# SPDX-License-Identifier: GPL-3.0-only
"""Exact stored ADV+++ English voice settings labels and original layout."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from .archive import ALIGN, HEADER, RECORD, SIGNATURE, aliases, read, size, write


FORMAT = 'vn_yox_plain:voice-settings-en'
ARCHIVE = 'vn_yox_plain:musicus-voice-settings'
DOC_CONFIG = {'variant':'musicus-en-voice-labels-v1'}
ARC_CONFIG = {'variant':'musicus-plain-yox-fixed-en-config-v1'}
ROW_SIZE, SLOT_SIZE, START = 512, 128, 32
RECORDS, OFFSET, BODY = 22, 8192, 645152
NAME, KEY = 'ui/voice-settings.txtcfg', 'record-00001'
LABELS = {'preview':(283,'Preview character '), 'volume':(315,'Adjust voice volume of character ')}
SOURCE_SIZE = 1170024
SKELETON = '89fbfac28c7bb6a3486a8437f27631fd59b4bac774dcf85d95a8b6e61124f2db'
RECORD_SKELETON = '22fb3dce26a041084672091fd9ded4fdddf30364ff9e1fcf0972370a3a69a35b'


def fields():
    return tuple((f'{name}-{i:02d}', START + (first+i)*ROW_SIZE, f'{i:02d}')
                 for name,(first,_) in LABELS.items() for i in range(16))


def masked(raw, start):
    digest = sha256()
    cursor = 0
    for _,at,_ in fields():
        begin = start + at
        digest.update(raw[cursor:begin])
        cursor = begin + SLOT_SIZE
    digest.update(raw[cursor:])
    return digest.hexdigest()


def label_bytes(value, suffix):
    if (type(value) is not str or not value.endswith(suffix) or len(value) < len(suffix)+2
            or not value[:-2].strip() or len(value)>SLOT_SIZE or any(ord(c)<32 or ord(c)==127 for c in value)):
        raise FormatError('text','Keep the original numbered voice setting and use plain text')
    try:
        wire=value.encode('cp932',errors='strict')
    except UnicodeError as error:
        raise FormatError('encoding','Voice setting text must be representable in CP932') from error
    if len(wire)>=SLOT_SIZE or wire.decode('cp932')!=value:
        raise FormatError('limit','Voice setting text exceeds its exact CP932 slot')
    return wire.ljust(SLOT_SIZE,b'\0')


class MusicusVoiceSettings:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def parse(self,raw,config):
        if not isinstance(config,Mapping) or dict(config)!=DOC_CONFIG:
            raise FormatError('config','Select the exact English voice settings projection')
        if type(raw) is not bytes or len(raw)!=BODY or masked(raw,0)!=RECORD_SKELETON:
            raise FormatError('metadata','Original voice settings record layout changed')
        units=[]
        for order,(key,at,suffix) in enumerate(fields()):
            slot=raw[at:at+SLOT_SIZE]
            try:
                text=slot.split(b'\0',1)[0].decode('cp932',errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding','Native voice settings require CP932 text') from error
            if label_bytes(text,suffix)!=slot:
                raise FormatError('metadata','Voice settings text lacks its original fixed slot')
            units.append(Unit(key,text,order=order))
        return Document(FORMAT,raw,tuple(units),None)

    def render(self,document,translations,config):
        original=self.parse(document.raw,config)
        if document!=original or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Native voice settings projection changed')
        entries=dict(translations)
        if len(entries)>32 or set(entries)-{u.key for u in original.units}:
            raise FormatError('mapping','Only qualified English voice settings labels are editable')
        output=bytearray(original.raw)
        for key,at,suffix in fields():
            if key in entries:
                output[at:at+SLOT_SIZE]=label_bytes(entries[key],suffix)
        return bytes(output)


class MusicusVoiceSettingsArchive:
    api_version, version, codec_id, can_write = 1, '1.0.0', ARCHIVE, True

    def __init__(self,check=lambda:None):
        self.check=check

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=ARC_CONFIG:
            raise GameAssetError('config','Select the exact uncompressed English MUSICUS configuration')

    def raw(self,source,config):
        self.validate_config(config)
        self.check()
        if size(source)!=SOURCE_SIZE:
            raise GameAssetError('size','MUSICUS configuration size differs from the pinned original')
        raw=read(source,0,SOURCE_SIZE)
        sign, directory,count=HEADER.unpack_from(raw)
        if sign!=SIGNATURE or directory%ALIGN or count!=RECORDS or directory+count*28!=len(raw):
            raise GameAssetError('layout','MUSICUS native configuration directory changed')
        all_entries=tuple(RECORD.iter_unpack(raw[directory:directory+RECORDS*RECORD.size]))
        if (all_entries[1]!=(OFFSET,BODY,0xffffffff,0)
                or any(level!=0xffffffff or key for _,_,level,key in all_entries)
                or masked(raw,OFFSET)!=SKELETON):
            raise GameAssetError('metadata','MUSICUS configuration requires the exact plain unchanged outer graph')
        try:
            MusicusVoiceSettings().parse(raw[OFFSET:OFFSET+BODY],DOC_CONFIG)
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code,'Invalid English native voice settings slots') from error
        return raw

    def inspect(self,source,config):
        raw=self.raw(source,config)
        return ArchiveIndex(ARCHIVE,(ArchiveMember(KEY,NAME,BODY),),sha256(raw).digest())

    def checked(self,source,index,config):
        raw=self.raw(source,config)
        if (type(index) is not ArchiveIndex or index.codec_id!=ARCHIVE or index.members!=(ArchiveMember(KEY,NAME,BODY),)
                or index.state!=sha256(raw).digest()):
            raise GameAssetError('snapshot','MUSICUS original settings changed during processing')
        return raw

    def read_member(self,source,index,key,output,config):
        if key!=KEY or aliases(source,output):
            raise GameAssetError('member','Select the original independent English settings record')
        raw=self.checked(source,index,config)
        write(output,raw[OFFSET:OFFSET+BODY])
        self.checked(source,index,config)

    def rebuild(self,source,index,replacements,output,config):
        raw=self.checked(source,index,config)
        if not isinstance(replacements,Mapping) or aliases(source,output) or size(output):
            raise GameAssetError('stream','Use independent empty settings output and a replacement mapping')
        items=dict(replacements)
        if set(items)-{KEY}:
            raise GameAssetError('member','Select exactly the qualified English settings record')
        if items:
            replacement=items[KEY]
            if size(replacement)!=BODY or aliases(source,replacement) or aliases(output,replacement):
                raise GameAssetError('stream','Replacement settings must retain their original size and independent stream')
            native=read(replacement,0,BODY)
            try:
                MusicusVoiceSettings().parse(native,DOC_CONFIG)
            except FormatError as error:
                raise GameAssetError(error.diagnostic.code,'Invalid settings replacement or unrelated native bytes changed') from error
            raw=raw[:OFFSET]+native+raw[OFFSET+BODY:]
        self.checked(source,index,config)
        write(output,raw)
