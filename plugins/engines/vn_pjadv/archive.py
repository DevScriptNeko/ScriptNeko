# SPDX-License-Identifier: GPL-3.0-only
"""Independent plain PAC2 transport. No script decoding or external runtime."""
from collections import Counter, OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from threading import RLock
from types import MappingProxyType
import struct
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

MAGIC=b'GAMEDAT PAC2'
CONFIG={'variant':'pac2-plain-flat-cp932-v1'}
COLLISION_CONFIG={'variant':'pac2-plain-flat-cp932-ordinal-collisions-v1'}
CHUNK=65536
MAX_BYTES=16*1024**3
MAX_MEMBER=256*1024**2
MAX_MEMBERS=100000
MAX_METADATA=32*1024**2


def fail(code,message): raise GameAssetError(code,message)


def length(stream):
    previous=stream.tell();stream.seek(0,2);size=stream.tell();stream.seek(previous)
    if type(size) is not int or size<0: fail('stream','Expected a seekable binary stream')
    return size


def aliases(left,right):
    if left is right:return True
    try:return left.fileno()==right.fileno()
    except (AttributeError,OSError,TypeError,ValueError):return False


@dataclass(frozen=True)
class _Extent:
    offset:int
    size:int


@dataclass(frozen=True)
class _Snapshot:
    size:int
    metadata:bytes
    entries:tuple


class PAC2ArchiveCodec:
    api_version=1
    codec_id='vn_pjadv:pac2'
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation
        self._cache=OrderedDict();self._cache_bytes=0;self._lock=RLock()

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config) not in (CONFIG,COLLISION_CONFIG):
            fail('config','Select the explicit plain flat CP932 PAC2 variant')

    def blocks(self,source,offset,count):
        source.seek(offset)
        while count:
            self.check();wanted=min(count,CHUNK);block=source.read(wanted)
            if type(block) is not bytes or not 0<len(block)<=wanted:fail('truncated','PAC2 binary source is truncated')
            self.check();count-=len(block);yield block

    def read(self,source,offset,count):return b''.join(self.blocks(source,offset,count))

    def write(self,output,block):
        self.check()
        if output.write(block)!=len(block):fail('stream','PAC2 output rejected a complete block')

    def copy(self,source,offset,count,output=None):
        digest=sha256()
        for block in self.blocks(source,offset,count):
            digest.update(block)
            if output is not None:self.write(output,block)
        return digest.digest()

    def facts(self,source,config,expected=None):
        self.validate_config(config);self.check();size=length(source)
        if not 16<=size<=MAX_BYTES:fail('limit','PAC2 native size is outside its budget')
        header=self.read(source,0,16)
        if expected is not None and (size!=expected.size or header!=expected.metadata[:16]):
            fail('conflict','PAC2 source header or length changed')
        if header[:12]!=MAGIC:fail('variant','Only standalone plain GAMEDAT PAC2 is supported')
        count=struct.unpack_from('<I',header,12)[0];base=16+40*count
        if not 1<=count<=MAX_MEMBERS or base>min(size,MAX_METADATA):fail('limit','PAC2 directory is outside its bounds')
        metadata=header+self.read(source,16,base-16)
        key=(config['variant'],size,metadata)
        with self._lock:
            entries=self._cache.get(key)
            if entries is not None:self._cache.move_to_end(key)
        if entries is None:
            entries=[];ranges=[]
            for ordinal in range(count):
                self.check()
                encoded=metadata[16+32*ordinal:16+32*(ordinal+1)].split(b'\0',1)[0]
                try:name=encoded.decode('cp932',errors='strict')
                except UnicodeError as error:raise GameAssetError('encoding','PAC2 names require plain CP932') from error
                if not name or '/' in name or '\\' in name:fail('variant','PAC2 variant requires flat native names')
                relative,stored=struct.unpack_from('<II',metadata,16+32*count+8*ordinal)
                offset=base+relative
                if stored>MAX_MEMBER or offset>size or stored>size-offset:fail('bounds','PAC2 member lies outside its source or budget')
                # Public validation is performed before cache retention too.
                ArchiveMember(f'member-{ordinal:06d}',name,stored)
                entries.append((name,offset,stored))
                if stored:ranges.append((offset,offset+stored))
            counts=Counter(unicodedata.normalize('NFC',name).casefold() for name,_,_ in entries)
            if any(count>1 for count in counts.values()):
                if dict(config)!=COLLISION_CONFIG:fail('duplicate','PAC2 names collide; select the explicit ordinal-collision projection variant')
                # Public paths must be unique. Native flat names and the entire
                # native name table remain literal and unchanged; ordinal keys
                # and private extents identify every separate record.
                entries=[(f'__pac2_member_{ordinal:06d}/{name}' if counts[unicodedata.normalize('NFC',name).casefold()]>1 else name,offset,stored)
                         for ordinal,(name,offset,stored) in enumerate(entries)]
            previous=base
            for start,end in sorted(ranges):
                if start<previous:fail('overlap','PAC2 member extents overlap')
                previous=end
            entries=tuple(entries)
            weight=len(metadata)+256+sum(len(name.encode('utf-8'))+256 for name,_,_ in entries)
            if weight<=MAX_METADATA:
                with self._lock:
                    old=self._cache.pop(key,None)
                    if old is not None:self._cache_bytes-=old[0]
                    while self._cache and (len(self._cache)>=2 or self._cache_bytes+weight>MAX_METADATA):
                        _,removed=self._cache.popitem(last=False);self._cache_bytes-=removed[0]
                    self._cache[key]=(weight,entries);self._cache_bytes+=weight
        else:
            entries=entries[1]
        return _Snapshot(size,metadata,entries)

    def inspect(self,source,config):
        state=self.facts(source,config)
        members=[]
        for ordinal,(name,offset,size) in enumerate(state.entries):
            self.check();members.append(ArchiveMember(f'member-{ordinal:06d}',name,size,_Extent(offset,size)))
        return ArchiveIndex(self.codec_id,tuple(members),state)

    def checked(self,source,index,config):
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=self.codec_id
                or type(index.api_version) is not int or index.api_version!=1 or type(index.members) is not tuple
                or type(index.state) is not _Snapshot or type(index.state.size) is not int
                or type(index.state.metadata) is not bytes or type(index.state.entries) is not tuple):
            fail('snapshot','PAC2 requires its original validated snapshot')
        state=index.state;canonical=self.facts(source,config,expected=state)
        if (state!=canonical or any(type(entry) is not tuple or len(entry)!=3
                or type(entry[0]) is not str or type(entry[1]) is not int or type(entry[2]) is not int
                for entry in state.entries)):
            fail('snapshot','PAC2 private snapshot differs from current canonical facts')
        lookup=getattr(index,'_members_by_key',None)
        if type(lookup) is not MappingProxyType or len(lookup)!=len(canonical.entries) or len(index.members)!=len(canonical.entries):
            fail('snapshot','PAC2 member lookup differs from canonical facts')
        for ordinal,(member,entry,key) in enumerate(zip(index.members,canonical.entries,lookup)):
            self.check();name,offset,size=entry;expected_key=f'member-{ordinal:06d}'
            if (type(member) is not ArchiveMember or type(member.key) is not str or member.key!=expected_key
                    or type(member.name) is not str or member.name!=name or type(member.size) is not int or member.size!=size
                    or type(member.state) is not _Extent or type(member.state.offset) is not int or member.state.offset!=offset
                    or type(member.state.size) is not int or member.state.size!=size
                    or type(key) is not str or key!=expected_key or lookup.get(key) is not member):
                fail('snapshot','PAC2 member or extent was changed')
        return canonical

    @staticmethod
    def ordinal(key,state):
        if type(key) is not str or len(key)!=13 or not key.startswith('member-') or not key[7:].isascii() or not key[7:].isdigit():
            fail('unknown_member','PAC2 member key is absent')
        number=int(key[7:])
        if number>=len(state.entries):fail('unknown_member','PAC2 member key is absent')
        return number

    @staticmethod
    def output(source,output):
        if aliases(source,output) or length(output)!=0 or output.tell()!=0:fail('stream','PAC2 output must be a separate empty stream')

    def read_member(self,source,index,key,output,config):
        state=self.checked(source,index,config);number=self.ordinal(key,state)
        _,offset,size=state.entries[number]
        self.output(source,output);self.write(output,b'');self.copy(source,offset,size,output)
        if self.checked(source,index,config)!=state:fail('conflict','PAC2 source changed during transport')

    def rebuild(self,source,index,replacements,output,config):
        state=self.checked(source,index,config)
        if not isinstance(replacements,Mapping):fail('contract','PAC2 replacements require a stream mapping')
        self.output(source,output);plans={}
        for key,stream in replacements.items():
            self.check();ordinal=self.ordinal(key,state);_,offset,stored=state.entries[ordinal]
            if aliases(source,stream) or aliases(output,stream):fail('stream','PAC2 replacements must be independent')
            size=length(stream)
            if size>MAX_MEMBER:fail('limit','PAC2 replacement exceeds its size budget')
            digest=self.copy(stream,0,size)
            if size!=stored or digest!=self.copy(source,offset,stored):plans[ordinal]=(stream,size,digest)
        metadata=bytearray(state.metadata);ending=state.size;count=len(state.entries);base=len(metadata)
        for ordinal in range(count):
            self.check()
            if ordinal in plans:
                _,size,_=plans[ordinal]
                if ending-base>0xffffffff:fail('limit','PAC2 appended offset exceeds its native field')
                struct.pack_into('<II',metadata,16+32*count+8*ordinal,ending-base,size);ending+=size
        if ending>MAX_BYTES:fail('limit','PAC2 rebuilt source exceeds its size budget')
        def verify():
            for stream,size,digest in plans.values():
                if length(stream)!=size or self.copy(stream,0,size)!=digest:fail('conflict','PAC2 replacement changed')
        verify()
        if self.checked(source,index,config)!=state:fail('conflict','PAC2 source changed before rebuild')
        for start in range(0,len(metadata),CHUNK):self.write(output,bytes(metadata[start:start+CHUNK]))
        self.copy(source,base,state.size-base,output)
        for ordinal in range(count):
            if ordinal in plans:
                stream,size,digest=plans[ordinal]
                if self.copy(stream,0,size,output)!=digest:fail('conflict','PAC2 replacement changed during copying')
        verify()
        if self.checked(source,index,config)!=state:fail('conflict','PAC2 source changed during rebuild')
