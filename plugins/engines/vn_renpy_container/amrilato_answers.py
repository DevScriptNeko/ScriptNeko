# SPDX-License-Identifier: GPL-3.0-only
"""Four inert, authored Rin expressions. Only their translated literals are exposed."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from tempfile import SpooledTemporaryFile
import ast,json
from scriptneko.sdk import ArchiveIndex,ArchiveMember,Document,FormatError,GameAssetError,Unit
from . import amrilato_practice_archive as regular
from . import amrilato_dictionary_wire as wire
from .amrilato_english_dictionary_archive import AmrilatoEnglishDictionaryArchive as Dictionary,ARCHIVE_CONFIG,CARRIER,stock_member
from .amrilato_english_markers import check
from .compiled_ui import symbol

FORMAT='vn_renpy_container:amrilato-answer-fragments'
CODEC='vn_renpy_container:amrilato-speech-archive'
MEMBER='amrilato-answers'
VIRTUAL='scriptneko-amrilato-answers.json'
LIMIT=128*1024
SCRIPT_PIN='7fc1654c7ab4cddda13473a1a5de446500435b1d2254208fb4c46ce2fa6b914c'
ORDER=(
    '708ea88c4b88b9001db6da2cc652c81e90e69ffa08aec5070280ffe3d6cc20e4','99b8c811b9a651ed7f11d82ee30b77d6dad492a688efdbe782aa15531eabe5b6',
    '65194bca681b3806d82ef83b82d192ddd7336a26e4cebbfec0ce73fe1720d85a','c3fb658ed19718bc172aa4f66d627d17e8b3a6721eb9123815da752b04d1dfc1',
    '7b40318b2a909bf4e83b0f4b54de4ac12faa57a3d2d9770f27d61f2658506895','91e11e7ef147734eedf31561756d6411799415cfba5d1a3c201bd876b13983f9',
    '4c549cd8d9eff3c227ae0711c0008f4526f48124b8992ace94f0a7bf9c0bf9fc','add5301c1f681a4e0e03615963166068bada47cbee08249039bbb2ba61986b74',
)
def digest(text):
    return sha256(text.encode()).hexdigest()
def need(value):
    if not value:raise FormatError('literal','Expected the eight Amrilato answer fragment keys')
def originals(raw):
    graph=wire.graph_for(raw)
    found={}
    for i,node in enumerate(graph.nodes):
        if symbol(graph,i)!=('renpy.ast','PyCode'):continue
        state=graph.nodes[node.state]
        record=graph.nodes[state.children[1]]
        if record.kind=='unicode' and digest(record.value)==SCRIPT_PIN:
            # Only parse a literal-bearing statement whose complete syntax was prequalified.
            for token in ast.walk(ast.parse(record.value.strip())):
                if isinstance(token,ast.Constant) and type(token.value) is str and (key:=digest(token.value)) in ORDER:
                    need(key not in found)
                    found[key]=token.value
    need(set(found)==set(ORDER))
    return found
def encode(source,targets):
    return regular.dictionary.stable_json([[k,source[k],targets.get(k,source[k])] for k in ORDER])
def decode(raw):
    need(type(raw) is bytes and 0<len(raw)<=LIMIT)
    try:
        table=json.loads(raw)
        need(type(table) is list and len(table)==8)
        source,changes={},{}
        for key,row in zip(ORDER,table):
            need(type(row) is list and len(row)==3 and row[0]==key)
            _,old,value=row
            need(type(old) is type(value) is str and digest(old)==key and value.strip()
                 and len(value.encode())<=4096 and '\r' not in value and '\n' not in value)
            check(old,value)
            source[key]=old
            if value!=old:changes[key]=value
        need(raw==encode(source,changes))
        return source,changes
    except (RecursionError,ValueError,UnicodeError) as e:
        raise FormatError('literal','Invalid Amrilato fragment table') from e
class Fragments:
    api_version=1
    format_id=FORMAT
    version='1.0.0'
    @staticmethod
    def validate_config(config):
        need(isinstance(config,Mapping) and dict(config)=={'variant':'amrilato-en-answer-v1','speaker':'Rin'})
    def parse(self,raw,config):
        self.validate_config(config)
        source,changes=decode(raw)
        rows=tuple(Unit(key,changes.get(key,source[key]),order=i,speaker=config['speaker']) for i,key in enumerate(ORDER))
        return Document(FORMAT,raw,rows,None)
    def render(self,document,replacements,config):
        need(type(document) is Document and document==self.parse(document.raw,config))
        source,changes=decode(document.raw)
        need(isinstance(replacements,Mapping) and not replacements.keys()-source.keys()
             and all(type(value) is str for value in replacements.values()))
        updated=encode(source,changes|dict(replacements))
        decode(updated)
        return updated

class Filtered(Dictionary):
    @staticmethod
    def read_sidecar(raw):
        return {k:v for k,v in wire.extract(raw).items() if digest(k) not in ORDER}
@dataclass(frozen=True,slots=True)
class Snapshot:
    inner:ArchiveIndex
    extra:bytes
class SpeechArchive:
    api_version=1
    version='1.0.0'
    codec_id=CODEC
    can_write=True
    validate_config=staticmethod(Dictionary.validate_config)
    def __init__(self,cancellation=None):
        self.parent=regular.PracticeDisplayArchive(cancellation)
        self.parent.parent=Filtered(self.parent.cancellation)
        self.native=self.parent.parent.native
    def inspect(self,source,config):
        original=self.parent.inspect(source,config)
        physical=original.state.ordinary.state.index
        members={m.name:m for m in physical.members}
        if 'am103.rpyc' not in members or VIRTUAL in members:
            raise GameAssetError('source_fingerprint','Expected the English Amrilato answer script')
        try:
            values=originals(stock_member(self.native,source,physical,members['am103.rpyc']))
            selected={}
            if CARRIER in members:
                edits=wire.extract(stock_member(self.native,source,physical,members[CARRIER]))
                selected={digest(k):v for k,v in edits.items() if digest(k) in ORDER}
            data=encode(values,selected)
            decode(data)
        except (ValueError,FormatError,IndexError,TypeError) as error:
            raise GameAssetError('source_fingerprint','Invalid Amrilato answer carrier') from error
        return ArchiveIndex(CODEC,original.members+(ArchiveMember(MEMBER,VIRTUAL,len(data)),),Snapshot(original,data))
    def checked(self,source,index,config):
        if type(index) is not ArchiveIndex or index.codec_id!=CODEC or type(index.state) is not Snapshot:
            raise GameAssetError('index','Expected the answer archive')
        fresh=self.inspect(source,config)
        if fresh!=index or fresh.state!=index.state:raise GameAssetError('source_changed','Archive differs')
        return fresh.state
    def read_member(self,source,index,member_key,output,config):
        self.validate_config(config)
        if member_key==MEMBER:
            data=self.checked(source,index,config).extra
            self.native.output(source,output)
            self.native.write(output,data)
            return
        if type(index) is not ArchiveIndex or index.codec_id!=CODEC or type(index.state) is not Snapshot:
            raise GameAssetError('index','Wrong answer archive')
        index.member(member_key)
        self.parent.read_member(source,index.state.inner,member_key,output,config)
    def rebuild(self,source,index,replacements,output,config):
        snap=self.checked(source,index,config)
        self.native.output(source,output)
        if not isinstance(replacements,Mapping) or len(replacements)>len(index.members):
            raise GameAssetError('contract','Unexpected Amrilato changes')
        jobs=dict(replacements)
        if MEMBER not in jobs:
            return self.parent.rebuild(source,snap.inner,jobs,output,config)
        block=jobs.pop(MEMBER)
        if block is source or block is output:
            raise GameAssetError('contract','Expected independent streams')
        try:
            block.seek(0)
            values,edits=decode(block.read(LIMIT+1))
            need(values==decode(snap.extra)[0])
            if not edits:
                return self.parent.rebuild(source,snap.inner,jobs,output,config)
            changes={values[k]:v for k,v in edits.items()}
            with SpooledTemporaryFile(max_size=32*1024**2) as interim:
                self.parent.rebuild(source,snap.inner,jobs,interim,config)
                current=self.native.inspect(interim,ARCHIVE_CONFIG)
                members={m.name:m for m in current.members}
                if CARRIER in members:
                    old=wire.extract(stock_member(self.native,interim,current,members[CARRIER]))
                    need(not changes.keys()&old.keys())
                    payload=wire.carrier(old|changes)
                    self.native.rebuild(interim,current,{members[CARRIER].key:BytesIO(payload)},output,ARCHIVE_CONFIG)
                else:
                    self.parent.parent.append(interim,output,wire.carrier(changes))
        except (FormatError,ValueError) as error:
            raise GameAssetError('native_replacement','Unsafe answer declaration') from error
