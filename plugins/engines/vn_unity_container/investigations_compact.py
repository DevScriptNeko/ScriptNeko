# SPDX-License-Identifier: GPL-3.0-only
"""Bounded lossless SDK intermediates; game outputs remain native Unity data."""
from collections import OrderedDict
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import pack,unpack_from
import zlib
from scriptneko.sdk import ArchiveIndex,ArchiveMember,ImageDocument,GameAssetError
from .archive import _write,_size
from .freeze import configuration,mapping
from .snapshot import same
from .somnium2_rgba_package import Binding,Snapshot,Borrowed,CheckedOutput
from .investigations_extended_graphics import InvestigationsExtendedGraphics
from .investigations_rgba_image import InvestigationsLosslessImage,VARIANT as STANDARD,UNITY,fail
from .investigations_packed16 import InvestigationsPacked16Image,VARIANT as PACKED
from .texture import MAX_BYTES
from .proof_facts import capture_draft,Oversize,primitive_heap
from types import MappingProxyType

MAGIC=b'SNIC2022';HEADER=48
VARIANT='investigations-unity2022-compact-native-images-v1'
IMAGE_VARIANT='investigations-unity2022-compact-lossless-image-v1'


def compress(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:fail('limit','Compact native image exceeds its decompressed budget')
    result=MAGIC+pack('<Q',len(raw))+sha256(raw).digest()+zlib.compress(raw,1)
    if len(result)>MAX_BYTES:fail('limit','Compact native image exceeds the unchanged SDK carrier bound')
    return result


def decompress(raw):
    if type(raw) is not bytes or not HEADER<len(raw)<=MAX_BYTES or raw[:8]!=MAGIC:fail('image','Expected the exact compact native image carrier')
    size=unpack_from('<Q',raw,8)[0]
    if not 1<=size<=MAX_BYTES:fail('limit','Compact image declares an invalid decompressed budget')
    decoder=zlib.decompressobj()
    try:body=decoder.decompress(raw[HEADER:],size+1)
    except zlib.error as error:raise GameAssetError('image','Invalid compact native image stream') from error
    if len(body)!=size or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or sha256(body).digest()!=raw[16:48]:
        fail('image','Compact native image is truncated, oversized or differs from its lineage witness')
    return body


@dataclass(frozen=True)
class CompactImageState:
    codec:str
    document:ImageDocument


class InvestigationsCompactImage:
    api_version,version,can_write,parallel_decode=1,'1.0.0',True,True
    codec_id='vn_unity_container:investigations-compact-image'

    def __init__(self,cancellation=None):
        self.standard=InvestigationsLosslessImage(cancellation);self.packed=InvestigationsPacked16Image(cancellation)

    @staticmethod
    def validate_config(config):
        if dict(configuration(config))!={'variant':IMAGE_VARIANT,'unity_version':UNITY}:fail('config','Select the exact Investigations compact image variant')

    def decode(self,raw,config):
        self.validate_config(config);native=decompress(raw)
        try:doc=self.standard.decode(native,{'variant':STANDARD,'unity_version':UNITY});kind='standard'
        except GameAssetError as error:
            if error.code!='variant':raise
            doc=self.packed.decode(native,{'variant':PACKED,'unity_version':UNITY});kind='packed16'
        return ImageDocument(self.codec_id,raw,doc.frames,CompactImageState(kind,doc))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id:fail('snapshot','Expected original compact image document')
        baseline=self.decode(document.raw,config)
        if not same(document,baseline):fail('snapshot','Compact image snapshot changed')
        targets=mapping(replacements,128)
        codec,variant=(self.standard,STANDARD) if baseline.state.codec=='standard' else (self.packed,PACKED)
        result=codec.encode(baseline.state.document,targets,{'variant':variant,'unity_version':UNITY})
        if not same(document,baseline):fail('snapshot','Compact image changed during caller callbacks')
        return document.raw if result==baseline.state.document.raw else compress(result)


@dataclass(frozen=True)
class CompactSnapshot(Snapshot):
    records:tuple


class Capture:
    def __init__(self,accept):self.output=BytesIO();self.accept=accept
    def __enter__(self):return self
    def write(self,raw):
        if self.output.tell()+len(raw)>MAX_BYTES:fail('limit','Native projection exceeds compact image budget')
        return self.output.write(raw)
    def __exit__(self,kind,*args):
        try:
            if kind is None:self.accept(self.output.getvalue())
        finally:self.output.close()


class InvestigationsCompactGraphics(InvestigationsExtendedGraphics):
    codec_id='vn_unity_container:investigations-compact-graphics'

    def __init__(self,cancellation=None):
        super().__init__(cancellation);self._compact_cache=None;self._compact_records=OrderedDict()
        self._compact_schema=dict(self.children[0]._proof_schema)
        self._compact_schema[CompactSnapshot]=(15,('children','readonly','locales','records'))
        self._compact_schema[Binding]=(16,('group','key'))

    def proof(self,index):
        if (type(index) is not ArchiveIndex or type(index.state) is not CompactSnapshot
                or type(index.state.children) is not tuple or len(index.state.children)!=len(self.groups)):
            fail('snapshot','Expected complete original compact source graph')
        if (type(index._members_by_key) is not MappingProxyType or len(index._members_by_key)!=len(index.members)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('snapshot','Compact source member lookup changed')
        # The public members and each native child are separately bounded.
        # Never widen the shared proof serializer to retain a whole-game graph.
        # Capture typed clones, hash length-delimited proof segments, and retain
        # only the resulting immutable fingerprint as cache authority.
        children=index.state.children
        root=ArchiveIndex(index.codec_id,index.members,CompactSnapshot((),index.state.readonly,index.state.locales,index.state.records))
        fingerprint=sha256(b'Investigations segmented native source proof v1\0')
        def segment(value):
            try:draft,private=capture_draft(value,self._compact_schema)
            except Oversize as error:raise GameAssetError('limit','Compact source proof segment exceeds its unchanged private budget') from error
            facts=draft.finish(self.check);fingerprint.update(pack('<Q',len(facts)));fingerprint.update(facts)
            return private
        private_root=segment(root);private_children=tuple(segment(child) for child in children)
        state=CompactSnapshot(private_children,private_root.state.readonly,private_root.state.locales,private_root.state.records)
        return fingerprint.digest(),ArchiveIndex(self.codec_id,private_root.members,state)

    @staticmethod
    def validate_config(config):
        if dict(configuration(config))!={'variant':VARIANT}:fail('config','Select the exact compact Investigations graphics closure')

    def witnesses(self,sources):
        return tuple((group['name'],*child._digest(sources[group['name']])) for group,child in zip(self.groups,self.children)),self.readonly_facts(sources)

    def inspect(self,sources,config,*,context):
        config=configuration(config);sources=mapping(sources,self.expected_files);self.inputs(sources,config,context)
        if type(self._compact_records) is not OrderedDict or len(self._compact_records)>len(self.groups):
            fail('snapshot','Invalid private compact descriptor cache container')
        try:primitive_heap(self._compact_records)
        except Oversize:self._compact_records.clear()
        before=self.witnesses(sources);children=[];members=[];records=[]
        for ordinal,group in enumerate(self.groups):
            child=self.children[ordinal];index=self.child_inspect(sources,ordinal,context);children.append(index)
            witness=before[0][ordinal];cached=self._compact_records.get(ordinal)
            native_witness=index.state.bundle_index.state
            if (native_witness.size,native_witness.source_sha256)!=(witness[1],witness[2]):
                fail('conflict','Native child source differs from its complete compact capture witness')
            if cached is not None and cached[0]==witness:
                selected=cached[1]
                if (type(selected) is not tuple or len(selected)!=len(index.members)
                        or any(type(record) is not tuple or len(record)!=5
                            or record[0]!=f'graphics-{ordinal:04d}-{member.key}' or record[1]!=member.size
                            or type(record[2]) is not bytes or len(record[2])!=32
                            or type(record[3]) is not int or not HEADER<record[3]<=MAX_BYTES
                            or type(record[4]) is not bytes or len(record[4])!=32
                            for member,record in zip(index.members,selected,strict=True))):
                    fail('snapshot','Private compact descriptor cache differs from its source-bound native index')
                for member,record in zip(index.members,selected,strict=True):
                    members.append(ArchiveMember(record[0],f'graphics-{ordinal:04d}/{member.name}',record[3],Binding(ordinal,member.key)))
                records.extend(selected);continue
            start=len(records)
            def factory(key):
                member=index.member(key)
                def receive(raw):
                    if len(raw)!=member.size:fail('conflict','Native projected byte count differs from its exact index')
                    compact=compress(raw);public=f'graphics-{ordinal:04d}-{key}'
                    members.append(ArchiveMember(public,f'graphics-{ordinal:04d}/{member.name}',len(compact),Binding(ordinal,key)))
                    records.append((public,len(raw),sha256(raw).digest(),len(compact),sha256(compact).digest()))
                return Capture(receive)
            child.read_members(sources[group['name']],index,tuple(m.key for m in index.members),factory,self.child_config(ordinal))
            self._compact_records[ordinal]=(witness,tuple(records[start:]))
            try:primitive_heap(self._compact_records)
            except Oversize:self._compact_records.clear()
        if self.witnesses(sources)!=before:fail('conflict','Complete native source graph changed during compact projection')
        result=ArchiveIndex(self.codec_id,tuple(members),CompactSnapshot(tuple(children),before[1],(context.source_locale,context.target_locale),tuple(records)))
        facts,_private=self.proof(result)
        self._compact_cache=(before,facts);return result

    def checked(self,sources,index,config,context):
        if type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or type(index.state) is not CompactSnapshot:
            fail('snapshot','Expected exact original compact image source index')
        facts,private=self.proof(index)
        self.inputs(sources,config,context);current=self.witnesses(sources)
        if self._compact_cache is None or self._compact_cache[0]!=current:
            self.inspect(sources,config,context=context)
        if (facts!=self._compact_cache[1] or private.state.locales!=(context.source_locale,context.target_locale)):
            fail('snapshot','Compact source lineage, members or language context changed')
        return private

    def read_members(self,sources,index,keys,open_output,config,*,context):
        config=configuration(config);sources=mapping(sources,self.expected_files);fresh=self.checked(sources,index,config,context)
        if type(keys) is not tuple or len(set(keys))!=len(keys) or not callable(open_output):fail('contract','Ordered unique compact image keys required')
        selected=tuple(fresh.member(key) for key in keys);records={r[0]:r for r in fresh.state.records};groups=OrderedDict()
        for member in selected:groups.setdefault(member.state.group,[]).append(member)
        for ordinal,items in groups.items():
            child=self.children[ordinal];mapping_keys={m.state.key:m.key for m in items}
            def factory(key):
                public=mapping_keys[key];record=records[public]
                def receive(raw):
                    compact=compress(raw)
                    if (len(raw),sha256(raw).digest(),len(compact),sha256(compact).digest())!=record[1:]:fail('conflict','Compact native projection differs from its complete source witness')
                    with CheckedOutput(open_output(public),sources) as output:
                        for offset in range(0,len(compact),65536):
                            self.check();_write(output,compact[offset:offset+65536])
                return Capture(receive)
            child.read_members(sources[self.groups[ordinal]['name']],fresh.state.children[ordinal],tuple(m.state.key for m in items),factory,self.child_config(ordinal))
        self.checked(sources,index,config,context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        self.checked(sources,index,config,context);targets=mapping(replacements)
        with ExitStack() as owned:
            native={}
            for key,incoming in targets.items():
                index.member(key);size=_size(incoming)
                if not HEADER<size<=MAX_BYTES:fail('limit','Compact replacement exceeds its bounded carrier')
                def capture():
                    parts=[]
                    for offset in range(0,size,65536):
                        self.check();incoming.seek(offset);body=incoming.read(min(65536,size-offset))
                        if type(body) is not bytes or len(body)!=min(65536,size-offset):fail('conflict','Compact replacement changed size')
                        parts.append(body)
                    if _size(incoming)!=size:fail('conflict','Compact replacement changed size')
                    return b''.join(parts)
                raw=capture()
                original=decompress(raw);incoming.seek(0)
                if capture()!=raw:fail('conflict','Compact replacement changed during capture')
                native[key]=owned.enter_context(BytesIO(original))
            super().rebuild(sources,index,native,outputs,config,context=context)
