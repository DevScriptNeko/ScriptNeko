# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered SDK projection of the validated Root Double PC text routes."""
from collections.abc import Mapping
from dataclasses import dataclass

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError, Unit
from .sn_native_io import read, size, write

from . import sn_compact, sn_repack_policy, sn_text


ARCHIVE='vn_yeti_regista:root-double-sn'
TEXT='vn_yeti_regista:root-double-sn-scene'
VARIANT='root-double-steam-1035581-english-v1'
SETTINGS={'variant':VARIANT}


def config(value, error):
    if not isinstance(value,Mapping) or value!=SETTINGS:
        raise error('config','Select exact Root Double English for Steam build 1035581')


class RootDoubleScene:
    api_version=1
    format_id=TEXT
    version='1.0.0'

    def validate_config(self,value):
        config(value,FormatError)

    def parse(self,raw,value):
        self.validate_config(value)
        try:
            fields,_=sn_text.analysis(raw)
        except (ValueError,TypeError) as error:
            raise FormatError('scene','Invalid exact Root Double scene') from error
        return Document(TEXT,raw,tuple(Unit(f'command-{f.command:08x}',f.text,speaker=f.speaker,order=order)
                                      for order,f in enumerate(fields)),sn_text.digest(raw))

    def render(self,document,translations,value):
        self.validate_config(value)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected original Root Double scene and translation mapping')
        fresh=self.parse(document.raw,value)
        if document!=fresh or document.state!=fresh.state:
            raise FormatError('snapshot','Root Double scene changed after opening')
        keys={unit.key for unit in fresh.units}
        if translations.keys()-keys:
            raise FormatError('key','Unknown Root Double message command')
        try:
            fields,_=sn_text.analysis(document.raw)
            targets={int(key.removeprefix('command-'),16):item for key,item in translations.items()}
            return sn_compact.padded_scene(document.raw,fields,targets)
        except ValueError as error:
            raise FormatError('text','Keep exact markup, and use nonempty printable ASCII for the stock font') from error


@dataclass(frozen=True)
class ArchiveSnapshot:
    group:tuple[bytes,...]
    packed_digest:str


class RootDoubleArchive:
    api_version=1
    version='1.0.0'
    codec_id=ARCHIVE
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation or Cancellation()

    def validate_config(self,value):
        config(value,GameAssetError)

    def read_stock(self,source):
        extent=size(source)
        if not 0<extent<=sn_text.lzss.MAXIMUM:
            raise GameAssetError('limit','Unsupported Root Double package extent')
        data=read(source,0,extent)
        self.cancellation.check()
        return data

    def inspect(self,source,value):
        self.validate_config(value)
        stock=self.read_stock(source)
        try:
            group=sn_text.scenes(sn_text.lzss.unpack(stock))
            keys=[]
            for number,scene in enumerate(group[:-1]):
                self.cancellation.check()
                fields,_=sn_text.analysis(scene)
                if fields:
                    keys.append(ArchiveMember(f'{number:03d}',f'scenario/{number:03d}.rds',len(scene)))
        except ValueError as error:
            raise GameAssetError('scene','Invalid Root Double scenario archive') from error
        if not keys:
            raise GameAssetError('scene','Root Double archive has no compatible visible messages')
        return ArchiveIndex(ARCHIVE,tuple(keys),ArchiveSnapshot(group,sn_text.digest(stock)))

    def snapshot(self,source,index,value):
        self.validate_config(value)
        if type(index) is not ArchiveIndex or index.codec_id!=ARCHIVE or type(index.state) is not ArchiveSnapshot:
            raise GameAssetError('snapshot','Expected indexed Root Double scenario archive')
        raw=self.read_stock(source)
        if sn_text.digest(raw)!=index.state.packed_digest:
            raise GameAssetError('snapshot','Root Double source changed after indexing')
        return raw,index.state.group

    def read_member(self,source,index,member_key,output,value):
        _,group=self.snapshot(source,index,value)
        member=index.member(member_key)
        scene=group[int(member.key)]
        if len(scene)!=member.size:
            raise GameAssetError('snapshot','Changed Root Double scene extent')
        write(output,scene)

    def rebuild(self,source,index,replacements,output,value):
        raw,group=self.snapshot(source,index,value)
        if not isinstance(replacements,Mapping) or set(replacements)-{member.key for member in index.members}:
            raise GameAssetError('member','Unknown Root Double replacement member')
        if not replacements:
            write(output,raw)
            return
        rebuilt=list(group)
        try:
            for key,stream in replacements.items():
                self.cancellation.check()
                extent=size(stream)
                if not 0<extent<=sn_text.MAX_MEMBER:
                    raise GameAssetError('limit','Unsupported Root Double scene extent')
                candidate=read(stream,0,extent)
                number=int(key)
                old=group[number]
                original,_=sn_text.analysis(old)
                translated,_=sn_text.analysis(candidate)
                if len(original)!=len(translated):
                    raise GameAssetError('scene','Root Double message references changed')
                targets={field.command:replacement.text for field,replacement in zip(original,translated,strict=True)
                         if field.text!=replacement.text}
                if sn_compact.padded_scene(old,original,targets)!=candidate:
                    raise GameAssetError('scene','Root Double replacement changed bytes outside its text pointers')
                rebuilt[number]=candidate
            result=sn_repack_policy.build(raw,group,rebuilt)[0] if rebuilt!=list(group) else raw
        except ValueError as error:
            raise GameAssetError('scene','Invalid Root Double scene rebuild') from error
        write(output,result)
