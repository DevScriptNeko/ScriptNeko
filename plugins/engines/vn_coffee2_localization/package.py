"""Explicit, fail-closed Polish CSV group. SPDX-License-Identifier: GPL-3.0-only

The provider is disabled and has no profile. It receives host-owned streams,
not filesystem paths. Polish is added only for a real edit after every
exposable UI translation is nonblank and other UI rows are confirmed empty.
This is not a claim that the game will display or select that language.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
import os

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativeFile, native_context_to_dict
from .dialogue import CoffeeDialogueCsv, CoffeeOriginalDialogueCsv, TOKENS, opaque_percent, read_rows
from .ui import CoffeeUICsv, VARIANT as UI_VARIANT
from .languages import add_polish

VARIANT='coffee2-polish-csv-group-v1'
MAX_FILES=64
MAX_FILE=16*1024*1024
MAX_TOTAL=64*1024*1024

def fail(code,message): raise GameAssetError(code,message)

def capture(value, maximum=MAX_FILES):
    if not isinstance(value,Mapping): fail('mapping','A bounded mapping is required')
    out={}
    for key,item in value.items():
        if type(key) is not str or key in out or len(out)>=maximum: fail('mapping','Invalid package mapping')
        out[key]=item
    return out

def config_value(config, variant=VARIANT):
    config=capture(config,8)
    if (set(config)!={'variant','dialogues','ui','settings','enable_polish_when_ui_complete'}
            or config['variant']!=variant or config['enable_polish_when_ui_complete'] is not True
            or type(config['dialogues']) not in (list,tuple) or not 1<=len(config['dialogues'])<=MAX_FILES-2
            or type(config['ui']) is not str or type(config['settings']) is not str):
        fail('config','Select the explicit Polish package and opt-in')
    names=(*config['dialogues'],config['ui'],config['settings'])
    if any(type(name) is not str for name in names): fail('config','Invalid package source name')
    try:
        for name in names: NativeFile(name)
    except (ValueError,UnicodeError) as error: raise GameAssetError('config','Invalid package source name') from error
    if len({name.casefold() for name in names})!=len(names): fail('config','Package source names collide')
    parent=PurePosixPath(config['ui']).parent
    if (any(PurePosixPath(name).parent!=parent for name in names)
            or PurePosixPath(config['ui']).name!='uiLocalization.csv'
            or PurePosixPath(config['settings']).name!='localizationSetting.json'
            or any(not name.endswith('.csv') for name in config['dialogues'])):
        fail('config','Package files do not have the qualified layout')
    return tuple(config['dialogues']),config['ui'],config['settings']

def read_all(stream, limit=MAX_FILE):
    try:
        stream.seek(0,2);size=stream.tell()
        if type(size) is not int or not 0<size<=limit:fail('limit','Source exceeds package limits')
        stream.seek(0);data=stream.read(size)
    except (AttributeError,OSError,ValueError,TypeError) as error: raise GameAssetError('stream','Readable seekable binary source required') from error
    if type(data) is not bytes or len(data)!=size: fail('stream','Source did not return its complete declared length')
    return data

def write_all(stream,data):
    try: written=stream.write(data)
    except (AttributeError,OSError,ValueError,TypeError) as error: raise GameAssetError('stream','Writable binary output required') from error
    if type(written) is not int or written!=len(data):fail('stream','Incomplete package output')

def aliases(a,b):
    if a is b:return True
    try:
        x,y=os.fstat(a.fileno()),os.fstat(b.fileno())
        return bool(x.st_ino and (x.st_dev,x.st_ino)==(y.st_dev,y.st_ino))
    except (AttributeError,OSError,TypeError,ValueError):return False

@dataclass(frozen=True)
class Snapshot:
    names:tuple
    hashes:tuple
    locales:tuple

class CoffeePolishPackage:
    api_version=2
    version='0.1.0'
    codec_id='vn_coffee2_localization:polish-csv-group'
    can_write=True
    batch_read_api_version=1
    variant = VARIANT
    dialogue_codec = CoffeeDialogueCsv

    def validate_context(self,config,*,context):
        config_value(config, self.variant)
        if native_context_to_dict(context)!={'source_locale':'en','target_locale':'pl'}:
            fail('context','This package requires English source and Polish target')

    def _sources(self,sources,config,context):
        self.validate_context(config,context=context)
        dialogues,ui,settings=config_value(config, self.variant);expected=(*dialogues,ui,settings)
        sources=capture(sources)
        if set(sources)!=set(expected):fail('sources','Every pinned language package file is required')
        values=tuple(sources.values())
        if any(aliases(a,b) for i,a in enumerate(values) for b in values[i+1:]):fail('stream','Source streams cannot alias')
        raw={};total=0
        for name in expected:
            raw[name]=read_all(sources[name]);total+=len(raw[name])
            if total>MAX_TOTAL:fail('limit','Package exceeds its aggregate byte budget')
        return sources,raw,(dialogues,ui,settings)

    def inspect(self,sources,config,*,context):
        sources,raw,(dialogues,ui,settings)=self._sources(sources,config,context)
        try:
            dialogue_codec = self.dialogue_codec()
            for name in dialogues: dialogue_codec.parse(raw[name], {'variant': dialogue_codec.variant})
            CoffeeUICsv().parse(raw[ui],{'variant':UI_VARIANT})
            add_polish(raw[settings],expected_sha256=sha256(raw[settings]).hexdigest())
        except ValueError as error:raise GameAssetError('format','Language package failed qualification') from error
        names=(*dialogues,ui,settings)
        members=tuple(ArchiveMember(f'csv-{i:04d}',name,len(raw[name])) for i,name in enumerate((*dialogues,ui)))
        state=Snapshot(names,tuple(sha256(raw[n]).hexdigest() for n in names),('en','pl'))
        return ArchiveIndex(self.codec_id,members,state)

    def _checked(self,sources,index,config,context):
        sources,raw,(dialogues,ui,settings)=self._sources(sources,config,context)
        names=(*dialogues,ui,settings)
        state=Snapshot(names,tuple(sha256(raw[n]).hexdigest() for n in names),('en','pl'))
        expected=tuple((f'csv-{i:04d}',name,len(raw[name])) for i,name in enumerate((*dialogues,ui)))
        if (type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or type(index.state) is not Snapshot
                or index.state!=state or any(type(m) is not ArchiveMember for m in index.members)
                or tuple((m.key,m.name,m.size) for m in index.members)!=expected
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('conflict','Language package snapshot changed')
        return sources,raw,(dialogues,ui,settings)

    def read_member(self,sources,index,key,output,config,*,context):
        sources,raw,_=self._checked(sources,index,config,context)
        member=index.member(key)
        if any(aliases(output,x) for x in sources.values()):fail('stream','Output cannot alias an original')
        write_all(output,raw[member.name]);self._checked(sources,index,config,context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        sources,raw,_=self._checked(sources,index,config,context)
        if (type(keys) not in (tuple,list) or len(keys)>MAX_FILES
                or any(type(key) is not str for key in keys) or len(set(keys))!=len(keys)):
            fail('mapping','Invalid package member keys')
        for key in keys:
            member=index.member(key)
            with open_output(key) as output:
                if any(aliases(output,x) for x in sources.values()):fail('stream','Output cannot alias an original')
                write_all(output,raw[member.name])
        self._checked(sources,index,config,context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        sources,raw,(dialogues,ui,settings)=self._checked(sources,index,config,context)
        replacements=capture(replacements);outputs=capture(outputs)
        if set(outputs)!=set(raw):fail('sources','Package outputs must match all inputs')
        if any(aliases(a,b) for a in sources.values() for b in outputs.values()):fail('stream','Output cannot alias an original')
        output_streams=tuple(outputs.values())
        if any(aliases(a,b) for i,a in enumerate(output_streams) for b in output_streams[i+1:]):fail('stream','Outputs cannot alias')
        for output in output_streams:
            try:output.seek(0,2);size=output.tell()
            except (AttributeError,OSError,TypeError,ValueError) as error:raise GameAssetError('stream','Empty seekable output required') from error
            if size!=0:fail('stream','Output must start empty')
        result=dict(raw);changed=False
        for key,incoming in replacements.items():
            member=index.member(key)
            if any(aliases(incoming,x) for x in (*sources.values(),*outputs.values())):fail('stream','Replacement cannot alias a source or output')
            candidate=read_all(incoming)
            if read_all(incoming)!=candidate:fail('conflict','Replacement changed during capture')
            if candidate==raw[member.name]:continue
            codec=CoffeeUICsv() if member.name==ui else self.dialogue_codec()
            cfg={'variant': codec.variant}
            try:
                before=codec.parse(raw[member.name],cfg);after=codec.parse(candidate,cfg)
                if [(u.key,u.source,u.speaker,u.gender) for u in before.units]!=[(u.key,u.source,u.speaker,u.gender) for u in after.units]:
                    fail('document_identity','CSV source identities or text changed')
                changes={a.key:b.target for a,b in zip(before.units,after.units,strict=True) if a.target!=b.target}
                if codec.render(before,changes,cfg)!=candidate:fail('document_integrity','CSV changed outside the allowed target cells')
            except ValueError as error:raise GameAssetError('document_integrity','CSV replacement failed qualification') from error
            result[member.name]=candidate;changed=True
        if changed:
            try:
                ui_doc=CoffeeUICsv().parse(result[ui],{'variant':UI_VARIANT})
                if ui_doc.diagnostics or any(not u.target or not u.target.strip() or opaque_percent(u.target)
                    or TOKENS.findall(u.target)!=TOKENS.findall(u.source) for u in ui_doc.units):
                    fail('ui_incomplete','Translate every available UI field before enabling Polish')
                text=result[ui].decode('utf-8-sig')
                for row in read_rows(text,normalize_quoted_lf=False,allow_record_crlf=False)[1:]:
                    if not row[0].value or not row[3].value:
                        if row[3].value or any(c.value for c in row[4:]):
                            fail('ui_incomplete','An unexposed UI row contains localizable data')
                result[settings]=add_polish(raw[settings],expected_sha256=sha256(raw[settings]).hexdigest())
            except ValueError as error:raise GameAssetError('ui_incomplete','Polish UI readiness could not be confirmed') from error
        self._checked(sources,index,config,context)
        for name,output in outputs.items():write_all(output,result[name])
        self._checked(sources,index,config,context)


class CoffeeOriginalPolishPackage(CoffeePolishPackage):
    codec_id = 'vn_coffee2_localization:coffee-original-polish-csv-group'
    variant = 'coffee-original-polish-csv-group-v1'
    dialogue_codec = CoffeeOriginalDialogueCsv
