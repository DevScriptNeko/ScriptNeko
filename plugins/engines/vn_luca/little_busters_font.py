# SPDX-License-Identifier: GPL-3.0-only
"""Exact Little Busters indexed font archive with one mirrored atlas."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import LucaPakCodec, _Entry, _Snapshot, _aliases, _fail, _length, _same
from .cz import CzImageCodec
from .loopers_pak import LoopersPak

ID='vn_luca:little-busters-clear-font-pak'
CONFIG={'variant':'little-busters-clear-indexed-font-v1'}
MAX_ARCHIVE=512*1024**2
PREFIX=18+1024
INFO=re.compile(r'info[0-9]{2}')
IMAGE_ID='vn_luca:little-busters-cz1-alpha-font'
IMAGE_CONFIG={'variant':'little-busters-cz1-alpha-font-v1'}


class LittleBustersFontImage(CzImageCodec):
    codec_id=IMAGE_ID

    @staticmethod
    def variant(config):
        if not isinstance(config,Mapping) or dict(config)!=IMAGE_CONFIG:
            _fail('config','Select exact Little Busters indexed CZ1 alpha atlas')
        return IMAGE_CONFIG['variant']

    def _parse(self,raw,variant):
        if variant!=IMAGE_CONFIG['variant']:
            _fail('config','Unqualified Little Busters font variant')
        if type(raw) is not bytes or len(raw)<PREFIX or raw[:4]!=b'CZ1\0':
            _fail('variant','Expected Little Busters native indexed CZ1')
        header=unpack_from('<I',raw,4)[0]
        canonical=raw
        if header==18:
            canonical=raw[:4]+b'\x0f\0\0\0'+raw[8:15]+raw[18:]
        native=super()._parse(canonical,'cz1-v1')
        if header==18:
            native=replace(native,header=raw[:18])
        if (native.depth!=8 or len(native.header) not in (15,18)
                or any(len(set(native.palette[i::4]))!=1 for i in range(3))):
            _fail('variant','Little Busters indexed CZ1 alpha palette differs')
        return native

    def _indexed(self,rgba,palette,*,preserve_palette=False):
        return super()._indexed(rgba,palette,preserve_palette=True)


class _Physical(LoopersPak):
    codec_id=ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            _fail('config','Select the exact original Little Busters font archive')

    def inspect(self,source,config):
        self.validate_config(config)
        size=_length(source)
        if not 2048<size<=MAX_ARCHIVE:
            _fail('bounds','Little Busters font archive exceeds source range')
        header=self._read(source,0,2048)
        if unpack_from('<8I',header)!=(2048,57,1,2048,0,0,0,0) or header[32:36]!=b'\0\2\0\0':
            _fail('variant','Unexpected Little Busters font archive metadata')
        names_at=40+57*8
        if unpack_from('<I',header,36)!=(names_at,):
            _fail('bounds','Unexpected Little Busters font name offset')
        names=header[names_at:].split(b'\0',57)
        if len(names)!=58 or any(names.pop()) or sorted(n for n in Counter(names).values()if n>1)!=[2,2]:
            _fail('variant','Little Busters font name directory differs')
        result=[]
        groups=Counter()
        for i,name in enumerate(names):
            try:
                name=name.decode('utf8','strict')
            except UnicodeError:
                _fail('variant','Little Busters font member encoding differs')
            if not 1<=len(name)<=80 or any(not c.isprintable()or c in '/\\:'for c in name):
                _fail('variant','Little Busters font member has unsafe name')
            units,length=unpack_from('<II',header,40+i*8)
            offset=units*2048
            if not 2048<=offset<size or not 1<=length<=min(size-offset,64*1024**2):
                _fail('bounds','Little Busters font member exceeds indexed extent')
            head=self._read(source,offset,min(length,PREFIX))
            if head[:4]==b'CZ1\0':
                h,w,r,depth=unpack_from('<IHHH',head,4)
                if length<=PREFIX or h not in (15,18) or not 0<w<=7500 or not 0<r<=5000 or depth!=8:
                    _fail('variant','Little Busters CZ1 atlas geometry differs')
                alpha=all(len(set(head[h+channel:h+1024:4]))==1 for channel in range(3))
                if not alpha:
                    _fail('variant','Little Busters font RGB palette is not constant')
                family='alpha-atlas'
            elif INFO.fullmatch(name):
                family='metrics'
            else:
                _fail('variant','Unexpected Little Busters font record')
            groups[family]+=1
            if i in (55,56):family='duplicate'
            result.append(ArchiveMember(f'member-{i:06d}',f'{family}/{i+1:02d}-{name}',length,_Entry(offset,length,i,i+1)))
        if groups!={'alpha-atlas':45,'metrics':12}:
            _fail('variant','Little Busters font family counts differ')
        spans=sorted((m.state.offset,m.state.offset+m.size)for m in result)
        if any(a[1]>b[0]for a,b in zip(spans,spans[1:])):
            _fail('bounds','Little Busters font payloads overlap')
        for left,right in ((7,55),(18,56)):
            a,b=result[left],result[right]
            if (names[left]!=names[right] or a.size!=b.size
                    or self._read(source,a.state.offset,a.size)!=self._read(source,b.state.offset,b.size)):
                _fail('variant','Little Busters font mirror no longer matches its native pair')
        members=tuple(result)
        return ArchiveIndex(ID,members,_Snapshot(size,header,sha256(header).digest(),2048,2,False,members,40,None))


class LittleBustersFontArchive(LoopersPak):
    codec_id=ID

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.physical=_Physical(cancellation)

    def validate_config(self,config):
        self.physical.validate_config(config)

    @staticmethod
    def visible(full):
        # A host workspace owns the canonical atlas; the matching physical
        # duplicate must be updated atomically and checked on every read.
        members=tuple(member for member in full.members if member.state.native_id!=57)
        return ArchiveIndex(ID,members,replace(full.state,members=members))

    def inspect(self,source,config):
        return self.visible(self.physical.inspect(source,config))

    def rebuild(self,source,index,replacements,output,config):
        visible=self._checked(source,index,config)
        full=self.physical.inspect(source,config)
        if not _same(visible,self.visible(full)):
            _fail('conflict','Little Busters font archive index changed')
        if not isinstance(replacements,Mapping) or not set(replacements)<={m.key for m in visible.members}:
            _fail('contract','Little Busters font replacement names a hidden member')
        chosen={}
        reserved=full.state.size
        for key,stream in replacements.items():
            member=visible.member(key)
            if ('-atlas/' not in member.name or _aliases(source,stream) or _aliases(output,stream)
                    or not PREFIX<_length(stream)<=64*1024**2):
                _fail('variant','Only separate bounded Little Busters font atlas streams may change')
            header_len=unpack_from('<I',self._read(source,member.state.offset,8),4)[0]+1024
            if self._read(source,member.state.offset,header_len)!=self._read(stream,0,header_len):
                _fail('variant','Little Busters atlas edits must retain native geometry and alpha palette')
            copies=2 if member.state.native_id==19 else 1
            reserved+=copies*(_length(stream)+2047)
            if reserved+2047>MAX_ARCHIVE:
                _fail('bounds','Little Busters modified font atlas sources exceed archive budget')
            chosen[key]=stream
            if copies==2:
                chosen[full.members[56].key]=stream
        return LucaPakCodec.rebuild(self.physical,source,full,chosen,output,config)
