# SPDX-License-Identifier: GPL-3.0-only
"""Independent NKNOEVL ordinary zlib member transport; no script interpreter."""
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from threading import RLock
from types import MappingProxyType
import struct
import os
import unicodedata
import zlib

from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError

CONFIG={'variant':'nknoevl-zlib-utf8-backslash-v1'}
MAGIC=struct.pack('<I',15)+b'NKNOEVL PACKAGE'
CHUNK=65536
MAX_BYTES=0xffffffff
MAX_MEMBER=256*1024**2
MAX_PREPARED=256*1024**2
MAX_METADATA=32*1024**2
MAX_MEMBERS=100000

def fail(code,message):raise GameAssetError(code,message)
def length(stream):
    old=stream.tell();stream.seek(0,2);size=stream.tell();stream.seek(old)
    if type(size) is not int or size<0:fail('stream','Expected a seekable binary stream')
    return size
def aliases(left,right):
    if left is right:return True
    try:
        left_fd,right_fd=left.fileno(),right.fileno()
        if left_fd==right_fd:return True
        left_stat,right_stat=os.fstat(left_fd),os.fstat(right_fd)
        return bool(left_stat.st_ino and right_stat.st_ino and
                    (left_stat.st_dev,left_stat.st_ino)==(right_stat.st_dev,right_stat.st_ino))
    except (AttributeError,OSError,TypeError,ValueError):return False

@dataclass(frozen=True)
class _Extent:
    offset:int
    stored:int
    raw:int

@dataclass(frozen=True)
class _Snapshot:
    size:int
    header:bytes
    footer:bytes
    index_offset:int
    directory:bytes
    entries:tuple

class NKArchiveCodec:
    api_version=1
    codec_id='vn_nknoevl:nkpack'
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;self._cache=OrderedDict();self._cache_bytes=0;self._lock=RLock()

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:fail('config','Select the explicit ordinary zlib UTF-8 NKNOEVL variant')

    def blocks(self,source,offset,count):
        source.seek(offset)
        while count:
            self.check();wanted=min(count,CHUNK);block=source.read(wanted)
            if type(block) is not bytes or not 0<len(block)<=wanted:fail('truncated','NKNOEVL binary input is truncated')
            self.check();count-=len(block);yield block

    def read(self,source,offset,count):return b''.join(self.blocks(source,offset,count))
    def write(self,output,block):
        self.check()
        if output.write(block)!=len(block):fail('stream','NKNOEVL output rejected a complete block')
    def copy(self,source,offset,count,output=None):
        digest=sha256()
        for block in self.blocks(source,offset,count):
            digest.update(block)
            if output is not None:self.write(output,block)
        return digest.digest()

    def facts(self,source,config,expected=None):
        self.validate_config(config);self.check();size=length(source)
        if not len(MAGIC)+12<=size<=MAX_BYTES:fail('limit','NKNOEVL source is outside native bounds')
        header=self.read(source,0,len(MAGIC));footer=self.read(source,size-4,4)
        if expected is not None and (size!=expected.size or header!=expected.header or footer!=expected.footer):
            fail('conflict','NKNOEVL source header, footer or size changed')
        if header!=MAGIC:fail('variant','Expected length-prefixed NKNOEVL PACKAGE')
        index_offset=(~struct.unpack('<I',footer)[0])&0xffffffff
        if not len(MAGIC)<=index_offset<size-4 or size-4-index_offset>MAX_METADATA:fail('bounds','NKNOEVL directory extent is outside its budget')
        directory=self.read(source,index_offset,size-4-index_offset);key=(size,header,footer,directory)
        with self._lock:
            cached=self._cache.get(key)
            if cached is not None:self._cache.move_to_end(key)
        if cached is not None:return _Snapshot(size,header,footer,index_offset,directory,cached[1])
        position=0
        def integer():
            nonlocal position
            if len(directory)-position<4:fail('truncated','NKNOEVL directory scalar is truncated')
            value=struct.unpack_from('<I',directory,position)[0];position+=4;return value
        def string():
            nonlocal position
            amount=integer()
            if not 0<amount<=1024 or amount>len(directory)-position:fail('bounds','NKNOEVL name extent is invalid')
            value=directory[position:position+amount];position+=amount;return value
        string() # Opaque package label is preserved literally in the directory.
        count=integer()
        if not 1<=count<=MAX_MEMBERS:fail('limit','NKNOEVL member count exceeds its budget')
        entries=[];names=set();ranges=[];expanded=0
        for ordinal in range(count):
            self.check();encoded=string()
            try:native=encoded.decode('utf-8',errors='strict')
            except UnicodeError as error:raise GameAssetError('encoding','NKNOEVL names require UTF-8') from error
            if '/' in native:fail('variant','This native NKNOEVL variant uses backslash separators')
            name=native.replace('\\','/');folded=unicodedata.normalize('NFC',name).casefold()
            if folded in names:fail('duplicate','NKNOEVL logical paths collide')
            names.add(folded);fields=position;offset=(~integer())&0xffffffff;raw=integer();stored=(~integer())&0xffffffff
            if raw>MAX_MEMBER or stored>MAX_MEMBER or offset<len(MAGIC) or offset>index_offset or stored>index_offset-offset:
                fail('bounds','NKNOEVL member exceeds its source or byte budget')
            ArchiveMember(f'member-{ordinal:06d}',name,raw)
            expanded+=raw
            if expanded>16*1024**3:fail('limit','NKNOEVL expanded member budget exceeded')
            entries.append((name,offset,stored,raw,fields))
            if stored:ranges.append((offset,offset+stored))
        if position!=len(directory):fail('trailing','NKNOEVL directory has unknown trailing fields')
        end=len(MAGIC)
        for start,ending in sorted(ranges):
            if start<end:fail('overlap','NKNOEVL member extents overlap')
            end=ending
        entries=tuple(entries);weight=len(directory)+len(header)+len(footer)+256+sum(len(name.encode('utf-8'))+320 for name,*_ in entries)
        if weight<=MAX_METADATA:
            with self._lock:
                old=self._cache.pop(key,None)
                if old is not None:self._cache_bytes-=old[0]
                while self._cache and (len(self._cache)>=2 or self._cache_bytes+weight>MAX_METADATA):
                    _,removed=self._cache.popitem(last=False);self._cache_bytes-=removed[0]
                self._cache[key]=(weight,entries);self._cache_bytes+=weight
        return _Snapshot(size,header,footer,index_offset,directory,entries)

    def inspect(self,source,config):
        state=self.facts(source,config)
        members=tuple(ArchiveMember(f'member-{i:06d}',name,raw,_Extent(offset,stored,raw)) for i,(name,offset,stored,raw,_) in enumerate(state.entries))
        return ArchiveIndex(self.codec_id,members,state)

    def checked(self,source,index,config):
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=self.codec_id
            or type(index.api_version) is not int or index.api_version!=1 or type(index.members) is not tuple or type(index.state) is not _Snapshot):
            fail('snapshot','NKNOEVL requires its original validated snapshot')
        state=index.state
        if (type(state.size) is not int or type(state.header) is not bytes or type(state.footer) is not bytes
            or type(state.index_offset) is not int or type(state.directory) is not bytes or type(state.entries) is not tuple):fail('snapshot','NKNOEVL private scalar types changed')
        canonical=self.facts(source,config,expected=state)
        if state!=canonical or any(type(x) is not tuple or len(x)!=5 or type(x[0]) is not str or any(type(v) is not int for v in x[1:]) for x in state.entries):
            fail('snapshot','NKNOEVL private snapshot differs from current literal metadata')
        lookup=getattr(index,'_members_by_key',None)
        if type(lookup) is not MappingProxyType or len(lookup)!=len(canonical.entries) or len(index.members)!=len(canonical.entries):fail('snapshot','NKNOEVL lookup differs from canonical facts')
        for i,(member,entry,key) in enumerate(zip(index.members,canonical.entries,lookup)):
            self.check();name,offset,stored,raw,_=entry;expected_key=f'member-{i:06d}'
            if (type(member) is not ArchiveMember or type(member.key) is not str or member.key!=expected_key or type(member.name) is not str or member.name!=name
                or type(member.size) is not int or member.size!=raw or type(member.state) is not _Extent
                or type(member.state.offset) is not int or member.state.offset!=offset or type(member.state.stored) is not int or member.state.stored!=stored
                or type(member.state.raw) is not int or member.state.raw!=raw or type(key) is not str or key!=expected_key or lookup.get(key) is not member):
                fail('snapshot','NKNOEVL public member or extent changed')
        return canonical

    @staticmethod
    def ordinal(key,state):
        if type(key) is not str or len(key)!=13 or not key.startswith('member-') or not key[7:].isascii() or not key[7:].isdigit():fail('unknown_member','NKNOEVL member key is absent')
        number=int(key[7:])
        if number>=len(state.entries):fail('unknown_member','NKNOEVL member key is absent')
        return number

    @staticmethod
    def output(source,output):
        if aliases(source,output) or length(output)!=0 or output.tell()!=0:fail('stream','NKNOEVL output must be a separate empty stream')

    def inflate(self,source,offset,stored,raw,output=None):
        decoder=zlib.decompressobj();count=0;digest=sha256()
        try:
            for block in self.blocks(source,offset,stored):
                value=decoder.decompress(block,raw-count+1);count+=len(value)
                if count>raw or decoder.unconsumed_tail or decoder.unused_data:fail('compression','NKNOEVL zlib output exceeds its exact member framing')
                digest.update(value)
                if output is not None:self.write(output,value)
        except zlib.error as error:raise GameAssetError('compression','NKNOEVL member is not a complete standard zlib stream') from error
        if not decoder.eof or count!=raw:fail('compression','NKNOEVL zlib size or EOF differs from its directory')
        self.check();return digest.digest()

    def read_member(self,source,index,key,output,config):
        state=self.checked(source,index,config);_,offset,stored,raw,_=state.entries[self.ordinal(key,state)]
        self.output(source,output);self.write(output,b'');self.inflate(source,offset,stored,raw,output)
        if self.checked(source,index,config)!=state:fail('conflict','NKNOEVL source changed during member transport')

    def rebuild(self,source,index,replacements,output,config):
        state=self.checked(source,index,config)
        if not isinstance(replacements,Mapping):fail('contract','NKNOEVL replacements require a stream mapping')
        self.output(source,output);plans={};prepared=0
        for key,stream in replacements.items():
            self.check();ordinal=self.ordinal(key,state);_,offset,stored,raw,_=state.entries[ordinal]
            if aliases(source,stream) or aliases(output,stream):fail('stream','NKNOEVL replacements must be independent streams')
            amount=length(stream)
            if amount>MAX_MEMBER:fail('limit','NKNOEVL replacement exceeds its budget')
            data=self.read(stream,0,amount);digest=sha256(data).digest()
            original=self.inflate(source,offset,stored,raw)
            if amount!=raw or digest!=original:
                encoder=zlib.compressobj(9);parts=[];compressed_size=0
                for start in range(0,len(data),CHUNK):
                    self.check();block=encoder.compress(data[start:start+CHUNK]);parts.append(block);compressed_size+=len(block)
                    if compressed_size+prepared>MAX_PREPARED:fail('limit','NKNOEVL prepared replacement budget exceeded')
                block=encoder.flush();parts.append(block);compressed_size+=len(block);prepared+=compressed_size
                if compressed_size>MAX_MEMBER or prepared>MAX_PREPARED:fail('limit','NKNOEVL stored replacement exceeds its byte budget')
                compressed=b''.join(parts);self.check()
                plans[ordinal]=(stream,amount,digest,compressed)
        def verify():
            for stream,amount,digest,_ in plans.values():
                if length(stream)!=amount or self.copy(stream,0,amount)!=digest:fail('conflict','NKNOEVL replacement changed')
        verify()
        if self.checked(source,index,config)!=state:fail('conflict','NKNOEVL source changed before rebuild')
        if not plans:
            self.copy(source,0,state.size,output);verify()
            if self.checked(source,index,config)!=state:fail('conflict','NKNOEVL source changed during no-op rebuild')
            return
        directory=bytearray(state.directory);ending=state.size
        for ordinal in sorted(plans):
            _,amount,_,compressed=plans[ordinal];fields=state.entries[ordinal][4]
            struct.pack_into('<III',directory,fields,(~ending)&0xffffffff,amount,(~len(compressed))&0xffffffff);ending+=len(compressed)
        if ending+len(directory)+4>MAX_BYTES:fail('limit','NKNOEVL append exceeds native uint32 offset bounds')
        self.copy(source,0,state.size,output)
        for ordinal in sorted(plans):
            compressed=plans[ordinal][3]
            for start in range(0,len(compressed),CHUNK):self.write(output,compressed[start:start+CHUNK])
        for start in range(0,len(directory),CHUNK):self.write(output,bytes(directory[start:start+CHUNK]))
        self.write(output,struct.pack('<I',(~ending)&0xffffffff));verify()
        if self.checked(source,index,config)!=state:fail('conflict','NKNOEVL source changed during rebuild')
