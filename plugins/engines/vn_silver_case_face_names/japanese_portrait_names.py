# SPDX-License-Identifier: GPL-3.0-only
"""Read and edit the installed Japanese FaceData portrait fields by exact source tag."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
import json

from .face_contact_archive import NATIVE, SHA, SOURCE, LinkedFaceJson, projection
from .face_contact_names import PATHS, native_label, parse
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.freeze import mapping
from plugins.vn_unity_container.grasshopper_native import GrasshopperSerialized
from plugins.vn_unity_container.silver_case_ui_package import externals, resolve
from plugins.vn_unity_container.v15_wire import Refusal
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError


ID='vn_silver_case_face_names:japanese-portrait-face-data'
CONFIG={'variant':'steam-476650-japanese-portrait-names-by-native-tag-v1'}
KEY='japanese-portrait-names'
NAME='Japanese-portrait-names.json'
MAX_PROJECTION=256*1024


@dataclass(frozen=True)
class State:
    native: ArchiveIndex
    objects: tuple
    labels: tuple
    payload: bytes


def fail(code,message):
    raise GameAssetError(code,message)


class SilverCaseJapanesePortraitArchive:
    api_version=1
    version='1.0.0'
    codec_id=ID
    can_write=True

    def __init__(self):
        self.native=GrasshopperSerialized()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('config','Select the exact Japanese FaceData title layout')

    def inspect(self, source, config):
        self.validate_config(config)
        native=self.native.inspect(source,NATIVE)
        if resolve(1,externals(native))!='globalgamemanagers.assets':
            fail('identity','Japanese FaceData does not resolve to the original script table')
        objects=[]
        titles={}
        native_fields=0
        for member in native.members:
            item=member.state
            if item.path_id not in PATHS:
                continue
            if item.class_id!=114 or not 36<=item.size<=64*1024:
                fail('identity','A Japanese FaceData object differs from the verified native class')
            raw=self.native.read(source,native.state.data_offset+item.relative_offset,item.size)
            try:
                rows=parse(raw)
            except (Refusal,UnicodeError) as error:
                raise GameAssetError('identity','A Japanese portrait changed its native FaceData shape') from error
            objects.append((item.path_id,member.key,raw))
            for row in rows:
                if not row.name_ja:
                    continue
                if row.name_ja!=titles.setdefault(row.tag,row.name_ja):
                    fail('identity','One native portrait tag has conflicting Japanese source labels')
                native_fields+=1
        if {path for path,_,_ in objects}!=PATHS or len(titles)!=80 or native_fields!=138:
            fail('identity','The verified Japanese portrait roster changed')
        labels=tuple(sorted(titles.items()))
        payload=projection(labels)
        return ArchiveIndex(ID,(ArchiveMember(KEY,NAME,len(payload)),),State(native,tuple(objects),labels,payload))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        if index!=fresh or index.state!=fresh.state:
            fail('conflict','The native Japanese portrait roster changed after import')
        return fresh.state

    def read_member(self,source,index,member_key,output,config):
        index.member(member_key)
        if _aliases(source,output):
            fail('stream','The Japanese portrait projection needs an independent output')
        _write(output,self.checked(source,index,config).payload)

    def rebuild(self,source,index,replacements,output,config):
        replacements=mapping(replacements,1)
        state=self.checked(source,index,config)
        if not replacements:
            return self.native.rebuild(source,state.native,{},output,NATIVE)
        index.member(KEY)
        if set(replacements)!={KEY}:
            fail('unknown_member','Only the exact Japanese portrait projection can be changed')
        stream=replacements[KEY]
        if _aliases(stream,source) or _aliases(stream,output):
            fail('stream','The Japanese portrait replacement needs an independent stream')
        size=_size(stream)
        if not 0<size<=MAX_PROJECTION:
            fail('limit','The Japanese portrait projection exceeds its byte limit')
        raw=self.native.read(stream,0,size)
        if self.native.read(stream,0,size)!=raw or _size(stream)!=size:
            fail('conflict','The Japanese portrait replacement changed during capture')
        try:
            incoming=json.loads(raw)
            if type(incoming) is not list or len(incoming)!=len(state.labels):
                fail('identity','The Japanese portrait roster size must remain unchanged')
            revised=[]
            for (tag,prior),row in zip(state.labels,incoming,strict=True):
                if type(row) is not dict or set(row)!={'id','name'} or row['id']!=tag:
                    fail('identity','Keep the Japanese source portrait tags and their order')
                native_label(row['name'])
                revised.append((tag,row['name']))
            if projection(revised)!=raw:
                fail('identity','Expected the canonical Japanese portrait projection')
            edits=dict(revised)
            changes={}
            for _,key,component in state.objects:
                pieces=[]
                cursor=0
                for row in parse(component):
                    if not row.name_ja or edits[row.tag]==row.name_ja:
                        continue
                    prior=native_label(row.name_ja)
                    begin=row.en_begin-len(prior)
                    if component[begin:row.en_begin]!=prior:
                        fail('identity','The Japanese string no longer immediately precedes its paired English field')
                    pieces.extend((component[cursor:begin],native_label(edits[row.tag])))
                    cursor=row.en_begin
                if pieces:
                    changes[key]=BytesIO(b''.join((*pieces,component[cursor:])))
        except GameAssetError:
            raise
        except (Refusal,UnicodeError,TypeError,ValueError) as error:
            raise GameAssetError('variant','Keep valid nonempty Japanese portrait titles and ordered source identities') from error
        self.native.rebuild(source,state.native,changes,output,NATIVE)


def profile():
    return {'profile_id':'profile_silver_case_face_names:windows-steam-476650-japanese-portrait-names',
            'version':'1.0.0','name':'The Silver Case — Japanese portrait names',
            'engine':'Unity 5.4.1p4 FaceData','edition':'Windows Steam app 476650','source_locales':['ja'],
            'vndb_id':'v20032','sources':[{'name':SOURCE,'sha256':SHA,
                'archive':{'codec_id':ID,'version':'1.0.0','config':CONFIG},'rules':[{'pattern':NAME,'kind':'dialogue',
                    'codec':{'codec_id':LinkedFaceJson.format_id,'version':'1.0.0','config':{'mapping':{
                        'records':[{'each':True}],'id':{'mode':'field','value':{'pointer':'/id'}},
                        'sources':[{'pointer':'/name'}],'targets':['/name'],'target_mode':'overwrite'}}}}]}]}
