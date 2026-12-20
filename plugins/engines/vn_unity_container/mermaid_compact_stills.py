"""Compact the exact Mermaid UnityFS8 still carriers after ordinary native rebuild."""

# SPDX-License-Identifier: GPL-3.0-only
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from struct import pack as struct_pack, unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import GameAssetError
from .archive import MAX_COUNT, _aliases, _size, _write
from .circus_storage import BLOCK, HEADER, NODE, STORAGE, pack as lz4hc
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT as FS_VARIANT
from .mermaid_archives import MermaidTextureArchive
from .mermaid_complete import MermaidCompleteArchive
from .mermaid_r8 import MermaidR8Archive
from .mermaid_small_complete import MermaidSmallCompleteArchive
from .offset_archive import BoundedSlice
from .projection import Projection

FS = {'variant': FS_VARIANT}
LIMIT = 1024**3


def require(value,message):
    if not value:
        raise GameAssetError('mermaid_stills',message)


class FastBundle(PlainUnityFSArchiveCodec):
    def _decode(self, raw, expected, method, limit):
        if method not in (2,3):
            return super()._decode(raw,expected,method,limit)
        require(0<expected<=limit,'Mermaid compressed block exceeds its bounded output')
        try:
            from lz4.block import LZ4BlockError,decompress
        except ImportError:
            return super()._decode(raw,expected,method,limit)
        try:
            measured=decompress(raw,uncompressed_size=expected)
        except LZ4BlockError as error:
            raise GameAssetError('compression','Mermaid stock LZ4 block is malformed') from error
        require(len(measured)==expected,'Mermaid stock LZ4 block has an unexpected decoded size')
        return measured


def unwrap(codec, stream, offset):
    size=_size(stream)
    lead=codec._read(stream,0,min(size,offset+160))
    header=lead[offset:]
    require(header.startswith(b'UnityFS\0'),'Expected the exact embedded Mermaid UnityFS signature')
    end=header.find(b'\0',12,76)
    end=header.find(b'\0',end+1,140) if end>=0 else -1
    require(end>=0 and end+21<=len(header),'Invalid Mermaid UnityFS header length')
    length,=unpack_from('>Q',header,end+1)
    padding=-(offset+length)%4
    require(length>=40 and offset+length+padding==size and codec._read(stream,offset+length,padding)==bytes(padding),
            'Mermaid UnityFS length or padding changed')
    captured=BoundedSlice(stream,offset,length)
    state=codec._inspect(captured,FS,private_node_limit=LIMIT).state
    require(state.format==8 and state.flags==0x243 and not any(state.metadata[:16]+state.header_padding+state.data_padding),
            'Mermaid compaction requires the exact plain UnityFS8 layout')
    return lead[:offset],captured,state


class ExpandedReads:
    def __init__(self,codec,source,state):
        self.codec=codec
        self.source=source
        self.blocks=state.blocks
        self.starts=tuple(block.virtual for block in state.blocks)
        self.end=state.expanded
        self.cache=(-1,b'')

    def block(self,index):
        block=self.blocks[index]
        if index!=self.cache[0]:
            raw=self.codec._read(self.source,block.physical,block.stored)
            method=block.flags&0x3f
            decoded=self.codec._decode(raw,block.expanded,method,self.codec._block_limit(method))
            self.cache=(index,decoded)
        return self.cache[1]

    def read(self,offset,count):
        require(0<=offset<=self.end-count and count>0,'Mermaid logical read exceeds its validated extent')
        position=offset
        ordinal=bisect_right(self.starts,offset)-1
        parts=[]
        while position<offset+count:
            native=self.blocks[ordinal]
            relative=position-native.virtual
            take=min(native.expanded-relative,offset+count-position)
            if native.flags&0x3f==0:
                parts.append(self.codec._read(self.source,native.physical+relative,take))
            else:
                parts.append(self.block(ordinal)[relative:relative+take])
            position+=take
            ordinal+=1
        return b''.join(parts)


def boundaries(stock, node, desired_size):
    first,last=node.offset,node.offset+min(node.size,desired_size)
    limit=0
    for index,block in enumerate(stock.blocks):
        if block.virtual>=last:
            break
        end=block.virtual+block.expanded
        if block.virtual<first or end>last:
            continue
        start=block.virtual-first
        while limit<start:
            size=min(BLOCK,start-limit)
            yield limit,size,None
            limit+=size
        yield start,block.expanded,index
        limit=end-first
    while limit<desired_size:
        take=min(BLOCK,desired_size-limit)
        yield limit,take,None
        limit+=take


def node_digest(reader,node):
    digest=sha256()
    for position in range(0,node.size,BLOCK):
        digest.update(reader.read(node.offset+position,min(BLOCK,node.size-position)))
    return digest.digest()


def compact_still(original, expanded, output, offset, cancellation=None):
    codec=FastBundle(cancellation)
    prefix,stock,old=unwrap(codec,original,offset)
    next_prefix,staged,new=unwrap(codec,expanded,offset)
    require(prefix==next_prefix and [(node.name,node.flags) for node in old.nodes]==[(node.name,node.flags) for node in new.nodes],
            'Mermaid rebuilt node identities differ from the stock archive')
    stock_reads,staged_reads=ExpandedReads(codec,stock,old),ExpandedReads(codec,staged,new)
    with TemporaryFile() as spool:
        table,parts,nodes=[],[],[]
        cursor=0

        def storage(raw,stock_block=None):
            if stock_block is not None and raw==stock_reads.block(stock_block):
                block=old.blocks[stock_block]
                table.append((block.expanded,block.stored,block.flags))
                parts.append((stock,block.physical,block.stored))
                return
            coded=lz4hc(raw)
            body,flag=(coded,3) if len(coded)<len(raw) else (raw,0)
            table.append((len(raw),len(body),flag))
            position=spool.tell()
            _write(spool,body)
            parts.append((spool,position,len(body)))

        for base,target in zip(old.nodes,new.nodes,strict=True):
            pad=(base.offset-cursor)%16
            if pad:
                storage(bytes(pad))
                cursor+=pad
            nodes.append(replace(target,offset=cursor))
            for position,count,previous in boundaries(old,base,target.size):
                codec._check()
                storage(staged_reads.read(target.offset+position,count),previous)
            cursor+=target.size
        require(0<len(table)<=MAX_COUNT and cursor<=LIMIT,'Mermaid compaction exceeds its native block or size budget')
        metadata=(bytes(16)+struct_pack('>I',len(table))+b''.join(STORAGE.pack(*row) for row in table)
                  +struct_pack('>I',len(nodes))+b''.join(NODE.pack(node.offset,node.size,node.flags)+node.name+b'\0' for node in nodes))
        encoded=lz4hc(metadata)
        header=bytearray(old.prefix)
        start=len(header)+len(old.header_padding)+len(encoded)
        padding=bytes(-start%16)
        final_size=start+len(padding)+sum(part[2] for part in parts)
        HEADER.pack_into(header,old.size_field,final_size,len(encoded),len(metadata),old.flags)
        projected=Projection([(bytes(header),0,len(header)),(old.header_padding,0,len(old.header_padding)),
                             (encoded,0,len(encoded)),(padding,0,len(padding)),*parts])
        verified=codec._inspect(projected,FS,private_node_limit=LIMIT).state
        require(verified.nodes==tuple(nodes) and verified.size==final_size,'Mermaid compaction changed its active native nodes')
        verified_reads=ExpandedReads(codec,projected,verified)
        for expected,actual in zip(new.nodes,verified.nodes,strict=True):
            require(node_digest(staged_reads,expected)==node_digest(verified_reads,actual),
                    'Mermaid compaction changed the contents of an active native node')
        _write(output,prefix)
        for data in codec._blocks(projected,0,final_size):
            codec._check()
            _write(output,data)
        _write(output,bytes(-(offset+final_size)%4))


class CompactRebuild:
    def rebuild(self, source, index, replacements, output, config):
        if not replacements:
            return super().rebuild(source,index,replacements,output,config)
        require(isinstance(replacements,Mapping) and not _aliases(source,output) and _size(output)==0
                and output.tell()==0 and not any(_aliases(output,candidate) for candidate in replacements.values()),
                'Expected an empty independent Mermaid export stream')
        with TemporaryFile() as staging:
            super().rebuild(source,index,replacements,staging,config)
            width=_size(source)
            ordinary_size=_size(staging)
            tolerance=max(64*1024,min(width//8,1024**2))
            codec=FastBundle(self.cancellation)
            if ordinary_size-width<=tolerance:
                for block in codec._blocks(staging,0,ordinary_size):
                    _write(output,block)
                return
            with TemporaryFile() as compact:
                compact_still(source,staging,compact,config['offset'],self.cancellation)
                compacted_size=_size(compact)
                winner,size=(compact,compacted_size) if compacted_size<ordinary_size else (staging,ordinary_size)
                for block in codec._blocks(winner,0,size):
                    _write(output,block)


class MermaidPackedBcArchive(CompactRebuild,MermaidTextureArchive):
    codec_id='vn_unity_container:mermaid-packed-bc-textures'


class MermaidPackedCompleteArchive(CompactRebuild,MermaidCompleteArchive):
    codec_id='vn_unity_container:mermaid-packed-complete-textures'


class MermaidPackedSmallArchive(CompactRebuild,MermaidSmallCompleteArchive):
    codec_id='vn_unity_container:mermaid-packed-small-textures'


class MermaidPackedR8Archive(CompactRebuild,MermaidR8Archive):
    codec_id='vn_unity_container:mermaid-packed-r8-textures'
