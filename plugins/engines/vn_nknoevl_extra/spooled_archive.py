# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary NKNOEVL with a separately selected bounded disk preparation policy.

Native layout, uint32 bounds and per-member limits remain unchanged. The
legacy codec keeps its original 256 MiB aggregate preparation limit.
"""
from collections.abc import Mapping
from hashlib import sha256
from tempfile import TemporaryFile
import struct
import zlib

from plugins.vn_nknoevl.archive import (NKArchiveCodec, CHUNK, MAX_MEMBER,
                                      MAX_BYTES, aliases, length, fail)

CONFIG = {'variant':'nknoevl-zlib-utf8-backslash-spooled-1g-v1'}


class NKSpooledArchive(NKArchiveCodec):
    codec_id = 'vn_nknoevl_extra:nkpack-spooled'
    max_spooled = 1024**3

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config) != CONFIG:
            fail('config','Select the explicit bounded spooled NKNOEVL variant')

    def rebuild(self, source, index, replacements, output, config):
        state = self.checked(source,index,config)
        if not isinstance(replacements,Mapping):
            fail('contract','NKNOEVL replacements require a stream mapping')
        self.output(source,output)
        original_source = self.copy(source,0,state.size)
        plans, selected = {}, []
        declared = len(replacements)
        if not 0 <= declared <= len(index.members):
            fail('contract','NKNOEVL replacement selection exceeds the source member count')
        seen = set()
        with TemporaryFile(mode='w+b') as spool:
            for key, stream in replacements.items():
                self.check()
                ordinal = self.ordinal(key,state)
                if key in seen or len(seen) >= declared:
                    fail('contract','NKNOEVL replacement selection changed during capture')
                seen.add(key)
                _,offset,stored,raw,_ = state.entries[ordinal]
                if aliases(source,stream) or aliases(output,stream):
                    fail('stream','NKNOEVL replacements must be independent streams')
                amount = length(stream)
                if amount > MAX_MEMBER:
                    fail('limit','NKNOEVL replacement exceeds its member budget')
                data = self.read(stream,0,amount)
                fingerprint = sha256(data).digest()
                selected.append((stream,amount,fingerprint))
                original_member = self.inflate(source,offset,stored,raw)
                if amount == raw and fingerprint == original_member:
                    continue
                start = spool.tell()
                encoder = zlib.compressobj(9)
                compressed_hash = sha256()
                for at in range(0,amount,CHUNK):
                    self.check()
                    block = encoder.compress(data[at:at+CHUNK])
                    if spool.tell()+len(block) > self.max_spooled:
                        fail('limit','NKNOEVL prepared disk spool exceeds its budget')
                    self.write(spool,block)
                    compressed_hash.update(block)
                block = encoder.flush()
                if spool.tell()+len(block) > self.max_spooled:
                    fail('limit','NKNOEVL prepared disk spool exceeds its budget')
                self.write(spool,block)
                compressed_hash.update(block)
                compressed_size = spool.tell()-start
                if compressed_size > MAX_MEMBER:
                    fail('limit','NKNOEVL stored member exceeds its original limit')
                plans[ordinal] = (stream,amount,fingerprint,start,compressed_size,compressed_hash.digest())
            if len(seen) != declared or len(replacements) != declared:
                fail('contract','NKNOEVL replacement selection changed during preparation')

            def verify_replacements():
                for stream,amount,fingerprint in selected:
                    if length(stream) != amount or self.copy(stream,0,amount) != fingerprint:
                        fail('conflict','NKNOEVL replacement changed during preparation')

            verify_replacements()
            if self.checked(source,index,config) != state or self.copy(source,0,state.size) != original_source:
                fail('conflict','NKNOEVL source changed before native rebuild')
            directory, ending = bytearray(state.directory), state.size
            for ordinal in sorted(plans):
                _,amount,_,_,stored,_ = plans[ordinal]
                fields = state.entries[ordinal][4]
                struct.pack_into('<III',directory,fields,(~ending)&0xffffffff,amount,(~stored)&0xffffffff)
                ending += stored
            if plans and ending+len(directory)+4 > MAX_BYTES:
                fail('limit','NKNOEVL append exceeds its native uint32 bounds')
            if self.copy(source,0,state.size,output) != original_source:
                fail('conflict','NKNOEVL source changed while copying native bytes')
            if plans:
                for ordinal in sorted(plans):
                    _,_,_,start,stored,fingerprint = plans[ordinal]
                    if self.copy(spool,start,stored,output) != fingerprint:
                        fail('conflict','NKNOEVL prepared native spool changed')
                for at in range(0,len(directory),CHUNK):
                    self.write(output,bytes(directory[at:at+CHUNK]))
                self.write(output,struct.pack('<I',(~ending)&0xffffffff))
            verify_replacements()
            if self.checked(source,index,config) != state or self.copy(source,0,state.size) != original_source:
                fail('conflict','NKNOEVL source changed during native rebuild')
