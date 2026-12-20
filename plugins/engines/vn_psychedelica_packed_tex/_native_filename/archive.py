# SPDX-License-Identifier: GPL-3.0-only
"""Independent plain LE20 Filename/Pack transport; native absolute extents."""
from collections import Counter,OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from threading import RLock
from types import MappingProxyType
import struct
import os
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

MAGIC=b'Filename'+b' '*12
CONFIG={'variant':'filename-pack-le20-align8-utf8-v1'}
COLLISION_CONFIG={'variant':'filename-pack-le20-align8-utf8-ordinal-collisions-v1'}
CHUNK=65536
MAX_BYTES=0x7fffffff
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
    try:
        left_fd,right_fd=left.fileno(),right.fileno()
        if left_fd==right_fd:return True
        left_stat,right_stat=os.fstat(left_fd),os.fstat(right_fd)
        return bool(left_stat.st_ino and right_stat.st_ino and (left_stat.st_dev,left_stat.st_ino)==(right_stat.st_dev,right_stat.st_ino))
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


class FilenameArchiveCodec:
    api_version=1
    codec_id='vn_filename_texture:pck'
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation
        self._cache=OrderedDict();self._cache_bytes=0;self._lock=RLock()

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def variant(config):
        if not isinstance(config,Mapping):fail('config','Filename/Pack requires explicit configuration')
        value=dict(config)
        if value not in (CONFIG,COLLISION_CONFIG):
            fail('config','Select the explicit plain LE20 Filename/Pack UTF-8 variant')
        return value['variant']

    @staticmethod
    def validate_config(config):FilenameArchiveCodec.variant(config)

    def blocks(self,source,offset,count):
        while count:
            self.check();source.seek(offset);wanted=min(count,CHUNK);block=source.read(wanted)
            if type(block) is not bytes or not 0<len(block)<=wanted:fail('truncated','Filename/Pack binary source is truncated')
            self.check();count-=len(block);offset+=len(block);yield block

    def read(self,source,offset,count):return b''.join(self.blocks(source,offset,count))

    def write(self,output,block):
        self.check()
        if output.write(block)!=len(block):fail('stream','Filename/Pack output rejected a complete block')

    def copy(self,source,offset,count,output=None):
        digest=sha256()
        for block in self.blocks(source,offset,count):
            digest.update(block)
            if output is not None:self.write(output,block)
        return digest.digest()

    def facts(self,source,config,expected=None):
        variant=self.variant(config);self.check();size=length(source)
        if not 56<=size<=MAX_BYTES:fail('limit','Filename/Pack native size exceeds its signed-offset variant budget')
        header=self.read(source,0,24)
        if expected is not None and (size!=expected.size or header!=expected.metadata[:24]):fail('conflict','Filename/Pack source header or length changed')
        if header[:20]!=MAGIC:fail('variant','Only plain LE20 Filename/Pack is supported')
        filename_end=struct.unpack_from('<I',header,20)[0];pack=(filename_end+7)//8*8
        if not 24<filename_end<=pack<=min(size-28,MAX_METADATA):fail('bounds','Filename section is outside its exact native bounds')
        pack_header=self.read(source,pack,28)
        if expected is not None and pack_header!=expected.metadata[pack:pack+28]:fail('conflict','Filename/Pack count/header changed before directory read')
        if pack_header[:20]!=b'Pack'+b' '*16:fail('variant','Expected the aligned LE20 Pack section')
        pack_size,count=struct.unpack_from('<II',pack_header,20);base=(pack+pack_size+7)//8*8
        if not 1<=count<=MAX_MEMBERS or pack_size!=28+8*count or base>min(size,MAX_METADATA) or 24+4*count>filename_end:
            fail('limit','Filename/Pack directory count or section size exceeds its bounds')
        metadata=header+self.read(source,24,base-24)
        if any(metadata[filename_end:pack]) or any(metadata[pack+pack_size:base]):fail('variant','Filename/Pack alignment bytes must be zero')
        key=(variant,size,metadata)
        with self._lock:
            entries=self._cache.get(key)
            if entries is not None:self._cache.move_to_end(key)
        if entries is None:
            entries=[];ranges=[]
            for ordinal in range(count):
                self.check()
                position=24+struct.unpack_from('<I',metadata,24+4*ordinal)[0]
                if not 24+4*count<=position<filename_end:fail('bounds','Filename pointer is outside its native string region')
                ending=metadata.find(b'\0',position,min(filename_end,position+1025))
                if ending<0:fail('encoding','Filename UTF-8 string is unterminated or too long')
                try:name=metadata[position:ending].decode('utf-8',errors='strict').replace('\\','/')
                except UnicodeError as error:raise GameAssetError('encoding','Filename names require UTF-8') from error
                offset,stored=struct.unpack_from('<II',metadata,pack+28+8*ordinal)
                if offset<base:fail('bounds','Filename/Pack member overlaps native metadata')
                if stored>MAX_MEMBER or offset>size or stored>size-offset:fail('bounds','Filename/Pack member lies outside its source or budget')
                # Public validation is performed before cache retention too.
                ArchiveMember(f'member-{ordinal:06d}',name,stored)
                entries.append((name,offset,stored))
                if stored:ranges.append((offset,offset+stored))
            counts=Counter(unicodedata.normalize('NFC',name).casefold() for name,_,_ in entries)
            if any(value>1 for value in counts.values()):
                if variant!=COLLISION_CONFIG['variant']:fail('duplicate','Filename/Pack names collide; select the explicit ordinal-projection variant')
                roots={unicodedata.normalize('NFC',name.split('/')[0]).casefold() for name,_,_ in entries}
                number=0
                while True:
                    namespace=f'__filename_ordinals_{number:06d}__'
                    if namespace not in roots:break
                    number+=1
                entries=[(f'{namespace}/member-{i:06d}/{name}' if counts[unicodedata.normalize('NFC',name).casefold()]>1 else name,offset,stored)
                         for i,(name,offset,stored) in enumerate(entries)]
            previous=base
            for start,end in sorted(ranges):
                if start<previous:fail('overlap','Filename/Pack member extents overlap')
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
            fail('snapshot','Filename/Pack requires its original validated snapshot')
        state=index.state;canonical=self.facts(source,config,expected=state)
        if (state!=canonical or any(type(entry) is not tuple or len(entry)!=3
                or type(entry[0]) is not str or type(entry[1]) is not int or type(entry[2]) is not int
                for entry in state.entries)):
            fail('snapshot','Filename/Pack private snapshot differs from current canonical facts')
        lookup=getattr(index,'_members_by_key',None)
        if type(lookup) is not MappingProxyType or len(lookup)!=len(canonical.entries) or len(index.members)!=len(canonical.entries):
            fail('snapshot','Filename/Pack member lookup differs from canonical facts')
        for ordinal,(member,entry,key) in enumerate(zip(index.members,canonical.entries,lookup)):
            self.check();name,offset,size=entry;expected_key=f'member-{ordinal:06d}'
            if (type(member) is not ArchiveMember or type(member.key) is not str or member.key!=expected_key
                    or type(member.name) is not str or member.name!=name or type(member.size) is not int or member.size!=size
                    or type(member.state) is not _Extent or type(member.state.offset) is not int or member.state.offset!=offset
                    or type(member.state.size) is not int or member.state.size!=size
                    or type(key) is not str or key!=expected_key or lookup.get(key) is not member):
                fail('snapshot','Filename/Pack member or extent was changed')
        return canonical

    @staticmethod
    def ordinal(key,state):
        if type(key) is not str or len(key)!=13 or not key.startswith('member-') or not key[7:].isascii() or not key[7:].isdigit():
            fail('unknown_member','Filename/Pack member key is absent')
        number=int(key[7:])
        if number>=len(state.entries):fail('unknown_member','Filename/Pack member key is absent')
        return number

    @staticmethod
    def output(source,output):
        if aliases(source,output) or length(output)!=0 or output.tell()!=0:fail('stream','Filename/Pack output must be a separate empty stream')

    def read_member(self,source,index,key,output,config):
        state=self.checked(source,index,config);number=self.ordinal(key,state)
        _,offset,size=state.entries[number]
        self.output(source,output);self.write(output,b'');self.copy(source,offset,size,output)
        if self.checked(source,index,config)!=state:fail('conflict','Filename/Pack source changed during transport')

    def rebuild(self,source,index,replacements,output,config):
        state=self.checked(source,index,config)
        if not isinstance(replacements,Mapping):fail('contract','Filename/Pack replacements require a stream mapping')
        self.output(source,output);plans={}
        for key,stream in replacements.items():
            self.check();ordinal=self.ordinal(key,state);_,offset,stored=state.entries[ordinal]
            if aliases(source,stream) or aliases(output,stream):fail('stream','Filename/Pack replacements must be independent')
            size=length(stream)
            if size>MAX_MEMBER:fail('limit','Filename/Pack replacement exceeds its size budget')
            digest=self.copy(stream,0,size)
            if size!=stored or digest!=self.copy(source,offset,stored):plans[ordinal]=(stream,size,digest)
        metadata=bytearray(state.metadata);ending=state.size;count=len(state.entries);base=len(metadata)
        pack=(struct.unpack_from('<I',metadata,20)[0]+7)//8*8
        for ordinal in range(count):
            self.check()
            if ordinal in plans:
                _,size,_=plans[ordinal]
                ending=(ending+7)//8*8
                if ending>MAX_BYTES:fail('limit','Filename/Pack appended offset exceeds its signed native field')
                struct.pack_into('<II',metadata,pack+28+8*ordinal,ending,size);ending+=size
        if plans:ending=(ending+7)//8*8
        if ending>MAX_BYTES:fail('limit','Filename/Pack rebuilt source exceeds its size budget')
        def verify():
            for stream,size,digest in plans.values():
                if length(stream)!=size or self.copy(stream,0,size)!=digest:fail('conflict','Filename/Pack replacement changed')
        verify()
        if self.checked(source,index,config)!=state:fail('conflict','Filename/Pack source changed before rebuild')
        for start in range(0,len(metadata),CHUNK):self.write(output,bytes(metadata[start:start+CHUNK]))
        self.copy(source,base,state.size-base,output)
        written=state.size
        for ordinal in range(count):
            if ordinal in plans:
                stream,size,digest=plans[ordinal]
                aligned=(written+7)//8*8
                if aligned>written:self.write(output,bytes(aligned-written))
                if self.copy(stream,0,size,output)!=digest:fail('conflict','Filename/Pack replacement changed during copying')
                written=aligned+size
        if plans and written<ending:self.write(output,bytes(ending-written))
        verify()
        if self.checked(source,index,config)!=state:fail('conflict','Filename/Pack source changed during rebuild')
