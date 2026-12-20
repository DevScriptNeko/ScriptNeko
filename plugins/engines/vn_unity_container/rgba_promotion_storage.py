# SPDX-License-Identifier: GPL-3.0-only
"""Private scoped append storage; public node/member size limits stay unchanged.

Large native nodes are private bounded streams, never oversized SDK members.
Changed node bodies append; unchanged original packed blocks remain exact.
Appended copies reuse original compressed blocks when their bytes are identical.
"""
from bisect import bisect_right
from dataclasses import dataclass,fields,replace
from hashlib import sha256
from struct import pack,pack_into
from tempfile import SpooledTemporaryFile
from zlib import crc32

from scriptneko.sdk import ArchiveIndex,GameAssetError
from .archive import (_Snapshot,MAX_ARCHIVE,MAX_COUNT,MAX_INDEX,CHUNK,
                      _aliases,_size,_write,_same)
from .circus_storage import CircusBundle,pack as compress
from .extended_bundle import VARIANT as BUNDLE
from .freeze import configuration,mapping
from .projection import Projection


def fail(code,message):raise GameAssetError(code,message)


@dataclass(frozen=True)
class StorageSnapshot(_Snapshot):
    source_sha256:bytes
    packed_sha256:bytes


@dataclass(frozen=True)
class PrivateNode:
    key:str
    name:str
    size:int
    state:object


class AppendUnityFSStorage(CircusBundle):
    """Subclass with an exact qualified_unity_version/scope_formats/scope_flags gate."""
    codec_id='vn_unity_container:private-scoped-rgba-append-storage'
    qualified_unity_version=None
    scope_formats=(7,)
    scope_flags=(0x43,)
    data_methods=(0,2,3)
    max_node=8*1024**3
    max_total=MAX_ARCHIVE
    append_block=128*1024

    @staticmethod
    def nodes(index):
        return tuple(PrivateNode(f'node-{n.ordinal:06d}',n.name.decode('utf8'),n.size,n)
                     for n in index.state.nodes)

    @classmethod
    def node(cls,index,key):
        for node in cls.nodes(index):
            if node.key==key:return node
        fail('member','Unknown private native Unity node')

    def inspect(self,source,config=None):
        config={'variant':BUNDLE} if config is None else config
        result=self._inspect(source,config,private_node_limit=self.max_node);s=result.state
        player,at=self._string(source,12);engine,_=self._string(source,at)
        if (self.qualified_unity_version is None or player!=b'5.x.x' or engine!=self.qualified_unity_version.encode('ascii')
                or s.format not in self.scope_formats or s.flags not in self.scope_flags
                or s.expanded>self.max_total
                or any((b.flags&63) not in self.data_methods or b.flags&~127 for b in s.blocks)):
            fail('variant','Select the explicitly qualified native Unity append-storage scope')
        complete,packed=sha256(),sha256();position=0
        for raw in self._blocks(source,0,s.size):
            self._check();complete.update(raw)
            left,right=max(s.data_start-position,0),min(s.data_end-position,len(raw))
            if left<right:packed.update(raw[left:right])
            position+=len(raw)
        if _size(source)!=s.size:fail('conflict','Native bundle changed during private byte witnessing')
        state=StorageSnapshot(**{f.name:getattr(s,f.name) for f in fields(_Snapshot)},
                              source_sha256=complete.digest(),packed_sha256=packed.digest())
        return ArchiveIndex(self.codec_id,result.members,state)

    def _checked(self,source,index,config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or type(index.state) is not StorageSnapshot
                or index.members is not index.state.members or len(index._members_by_key)!=len(index.members)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('snapshot','Expected the original private Unity append-storage snapshot')
        fresh=self.inspect(source,config)
        if not _same(index,fresh):fail('conflict','Native bundle bytes or complete typed snapshot changed')
        return fresh

    def original_block(self,source,block):
        packed=self._read(source,block.physical,block.stored)
        body=self._decode(packed,block.expanded,block.flags&63,self._block_limit(block.flags&63))
        return packed,body

    def virtual_crc32(self,source,index,config=None):
        """CRC of the full decompressed virtual stream, including opaque gaps."""
        config={'variant':BUNDLE} if config is None else config
        fresh=self._checked(source,index,config);value=0;submitted=sha256()
        for block in fresh.state.blocks:
            self._check();packed,body=self.original_block(source,block)
            submitted.update(packed);value=crc32(body,value)
        if submitted.digest()!=fresh.state.packed_sha256:fail('conflict','CRC input blocks differ from their private byte witness')
        self._checked(source,index,config);return value

    def rebuild(self,source,index,replacements,output,config=None):
        try:
            config=configuration({'variant':BUNDLE} if config is None else config)
            replacements=mapping(replacements)
        except ValueError as error:raise GameAssetError('mapping','Invalid private native node replacements') from error
        canonical=self._checked(source,index,config);state=canonical.state;self._output(source,output)
        nodes=self.nodes(canonical);known={n.key:n for n in nodes}
        if any(k not in known for k in replacements):fail('member','Unknown private native node target')
        changed={};table=[];parts=[];expanded=state.expanded
        starts=tuple(b.virtual for b in state.blocks)
        with SpooledTemporaryFile(max_size=2*1024**2) as encoded_spool:
            def encoded(body,high=0):
                data=compress(body)
                if self._decode(data,len(body),3,self._block_limit(3))!=body:fail('compression','Appended native block failed exact decompression')
                offset=encoded_spool.tell();_write(encoded_spool,data)
                table.append((len(body),len(data),3|high));parts.append((offset,len(data)))

            for node in nodes:
                if node.key not in replacements:continue
                incoming=replacements[node.key]
                if _aliases(source,incoming) or _aliases(output,incoming):fail('stream','Private native targets must be independent streams')
                size=_size(incoming)
                if not 0<=size<=self.max_node:fail('limit','Private native node exceeds its selected byte budget')
                if size!=node.size and (any(state.metadata[:16]) or any(state.header_padding) or any(state.data_padding)):
                    fail('hash','Opaque native hash/alignment metadata forbids changed append rebuilding')
                with SpooledTemporaryFile(max_size=2*1024**2) as frozen:
                    digest=sha256()
                    for raw in self._blocks(incoming,0,size):digest.update(raw);_write(frozen,raw)
                    again=sha256()
                    for raw in self._blocks(incoming,0,size):again.update(raw)
                    if _size(incoming)!=size or again.digest()!=digest.digest():fail('conflict','Native node target changed during freezing')
                    before=sha256()
                    for raw in self._plain_range(source,state,node.state):before.update(raw)
                    if size==node.size and before.digest()==digest.digest():continue
                    if any(state.metadata[:16]) or any(state.header_padding) or any(state.data_padding):
                        fail('hash','Opaque native hash/alignment metadata forbids changed append rebuilding')
                    padding=(-expanded)%16
                    if size>self.max_total-expanded-padding:fail('limit','Appended private native data exceeds the selected virtual-stream bound')
                    if padding:encoded(bytes(padding));expanded+=padding
                    changed[node.key]=(expanded,size);expanded+=size
                    cursor=0
                    while cursor<size:
                        self._check()
                        if cursor<node.size:
                            position=node.state.offset+cursor;ordinal=bisect_right(starts,position)-1
                            if ordinal<0:fail('bounds','Native node has no covering original block')
                            block=state.blocks[ordinal];end=block.virtual+block.expanded
                            count=min(end-position,node.size-cursor,size-cursor)
                            candidate=self._read(frozen,cursor,count)
                            original_packed,original=self.original_block(source,block)
                            if position==block.virtual and count==block.expanded and candidate==original:
                                at=encoded_spool.tell();_write(encoded_spool,original_packed)
                                table.append((block.expanded,block.stored,block.flags));parts.append((at,block.stored));cursor+=count
                                continue
                            high=block.flags&64
                        else:
                            count=min(self.append_block,size-cursor);candidate=self._read(frozen,cursor,count)
                            tail_position=node.state.offset+max(0,node.size-1);ordinal=max(0,bisect_right(starts,tail_position)-1)
                            high=state.blocks[ordinal].flags&64 if state.blocks else 0
                        for at in range(0,len(candidate),self.append_block):encoded(candidate[at:at+self.append_block],high)
                        cursor+=count
            self._checked(source,index,config)
            if not changed:
                copied=sha256()
                for raw in self._blocks(source,0,state.size):copied.update(raw);_write(output,raw)
                if copied.digest()!=state.source_sha256:fail('conflict','Submitted unchanged bundle differs from its source witness')
                self._checked(source,index,config);return
            if any(state.metadata[:16]) or any(state.header_padding) or any(state.data_padding):
                fail('hash','Opaque native hash/alignment metadata forbids changed append rebuilding')
            if len(state.blocks)+len(table)>MAX_COUNT:fail('limit','Appended native block directory exceeds its bounded count')
            metadata=bytearray(state.metadata[:16]+pack('>i',len(state.blocks)+len(table)))
            for b in state.blocks:metadata+=pack('>IIH',b.expanded,b.stored,b.flags)
            for b in table:metadata+=pack('>IIH',*b)
            metadata+=pack('>i',len(state.nodes))
            for node in nodes:
                offset,size=changed.get(node.key,(node.state.offset,node.size));metadata+=pack('>qqI',offset,size,node.state.flags)+node.state.name+b'\0'
            if len(metadata)>MAX_INDEX:fail('limit','Appended native metadata exceeds its byte budget')
            stored=self._encode_metadata(metadata,state.flags&63)
            if len(stored)>MAX_INDEX:fail('limit','Appended encoded native metadata exceeds its byte budget')
            prefix=bytearray(state.prefix);header_size=len(prefix)+len(state.header_padding)
            data_start=header_size if state.flags&0x80 else header_size+len(stored)
            padding=bytes(-data_start%16) if state.flags&0x200 else b''
            total=header_size+len(stored)+len(padding)+(state.data_end-state.data_start)+sum(n for _,n in parts)
            if total>MAX_ARCHIVE:fail('limit','Native physical append output exceeds16GiB')
            pack_into('>QIII',prefix,state.size_field,total,len(stored),len(metadata),state.flags)
            plan_parts=[(bytes(prefix),0,len(prefix)),(state.header_padding,0,len(state.header_padding))]
            if not state.flags&0x80:plan_parts.append((stored,0,len(stored)))
            plan_parts.extend(((padding,0,len(padding)),(source,state.data_start,state.data_end-state.data_start)))
            plan_parts.extend((encoded_spool,at,n) for at,n in parts)
            if state.flags&0x80:plan_parts.append((stored,0,len(stored)))
            plan=Projection(plan_parts);fresh=self.inspect(plan,config)
            expected=tuple(replace(n.state,offset=changed[n.key][0],size=changed[n.key][1]) if n.key in changed else n.state for n in nodes)
            if plan.size!=total or fresh.state.nodes!=expected:fail('bounds','Private native append plan changed node identities or extents')
            # Validate the exact immutable source bytes actually submitted to
            # the output. A later matching reread cannot hide an ABA swap.
            _write(output,bytes(prefix));_write(output,state.header_padding)
            if not state.flags&0x80:_write(output,stored)
            _write(output,padding);copied=sha256()
            for raw in self._blocks(source,state.data_start,state.data_end-state.data_start):copied.update(raw);_write(output,raw)
            if copied.digest()!=state.packed_sha256:fail('conflict','Submitted original packed blocks differ from their private witness')
            for at,n in parts:
                for raw in self._blocks(encoded_spool,at,n):_write(output,raw)
            if state.flags&0x80:_write(output,stored)
            self._checked(source,index,config)
