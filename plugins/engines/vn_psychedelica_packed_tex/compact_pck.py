# SPDX-License-Identifier: GPL-3.0-only
"""Contiguous Filename/Pack bodies with witnessed relative16 zero alignment.

Opt-in compact writer for the large PBB Bust1 archive. Keeps the existing signed
2GiB native limit. Unknown gaps, reordered/aliased members and nonzero padding
are rejected. Every name/header byte stays exact except certified offset/size
slots. The default append-only FilenameArchiveCodec is unchanged.
"""
from collections.abc import Mapping
import struct

from ._native_filename.archive import (FilenameArchiveCodec, CONFIG as BASE_CONFIG,
    MAX_BYTES, MAX_MEMBER, CHUNK, aliases, length, fail)

CONFIG={'variant':'pbb-bust1-relative16-compact-v1'}


def align(n):return (n+15)//16*16


class CompactPck(FilenameArchiveCodec):
    codec_id='vn_psychedelica_packed_tex:compact-pck'
    version='1.0.0'

    @staticmethod
    def variant(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('config','Select the explicit relative16 contiguous PCK variant')
        return BASE_CONFIG['variant']

    @staticmethod
    def validate_config(config):CompactPck.variant(config)

    def contiguous(self,source,index,config):
        state=self.checked(source,index,config);base=len(state.metadata);previous=base
        for _,offset,size in state.entries:
            if not size or offset!=base+align(previous-base):
                fail('variant','Compact PCK requires positive, native-order relative16 contiguous members')
            if any(self.read(source,previous,offset-previous)):
                fail('variant','Compact PCK refuses unknown nonzero inter-member bytes')
            previous=offset+size
        if state.size!=align(previous) or any(self.read(source,previous,state.size-previous)):
            fail('variant','Compact PCK requires only known absolute16 zero tail alignment')
        return state

    def inspect(self,source,config):
        index=super().inspect(source,config);self.contiguous(source,index,config);return index

    def rebuild(self,source,index,replacements,output,config):
        state=self.contiguous(source,index,config)
        if not isinstance(replacements,Mapping):fail('contract','Compact PCK requires a native replacement stream map')
        self.output(source,output);plans={};base=len(state.metadata)
        for key,stream in replacements.items():
            ordinal=self.ordinal(key,state);_,offset,stored=state.entries[ordinal]
            if aliases(source,stream) or aliases(output,stream):fail('stream','Compact PCK streams must be independent')
            size=length(stream)
            if size>MAX_MEMBER:fail('limit','Compact PCK replacement exceeds member budget')
            witness=self.copy(stream,0,size)
            if size!=stored or witness!=self.copy(source,offset,stored):plans[ordinal]=(stream,size,witness)
        original=self.copy(source,0,state.size)
        if not plans:
            if self.copy(source,0,state.size,output)!=original:fail('conflict','Compact PCK source changed during no-op')
            if self.contiguous(source,index,config)!=state:fail('conflict','Compact PCK directory changed')
            return
        metadata=bytearray(state.metadata)
        pack=(struct.unpack_from('<I',metadata,20)[0]+7)//8*8
        cursor=base;placements=[]
        for ordinal,(_,offset,stored) in enumerate(state.entries):
            target=base+align(cursor-base);size=plans[ordinal][1] if ordinal in plans else stored
            if size<=0 or target>MAX_BYTES or size>MAX_BYTES-target:
                fail('limit','Compact PCK retains its signed native size/offset budget')
            struct.pack_into('<II',metadata,pack+28+8*ordinal,target,size)
            placements.append((target,size));cursor=target+size
        ending=align(cursor)
        if ending>MAX_BYTES:fail('limit','Compact PCK output exceeds its signed native size budget')
        def verify_replacements():
            for stream,size,witness in plans.values():
                if length(stream)!=size or self.copy(stream,0,size)!=witness:
                    fail('conflict','Compact PCK replacement changed')
        verify_replacements()
        if self.contiguous(source,index,config)!=state:fail('conflict','Compact PCK source directory changed before writing')
        for start in range(0,len(metadata),CHUNK):self.write(output,bytes(metadata[start:start+CHUNK]))
        written=base
        for ordinal,((_,offset,stored),(target,size)) in enumerate(zip(state.entries,placements)):
            self.check()
            if target>written:self.write(output,bytes(target-written))
            if ordinal in plans:
                stream,size,witness=plans[ordinal]
                if self.copy(stream,0,size,output)!=witness:fail('conflict','Compact PCK changed replacement during write')
            else:self.copy(source,offset,stored,output)
            written=target+size
        if ending>written:self.write(output,bytes(ending-written))
        verify_replacements()
        if self.copy(source,0,state.size)!=original or self.contiguous(source,index,config)!=state:
            fail('conflict','Compact PCK source changed during writing')
