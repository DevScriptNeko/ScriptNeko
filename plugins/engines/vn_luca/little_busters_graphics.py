# SPDX-License-Identifier: GPL-3.0-only
"""Clear 2017 Little Busters PAK graphic variants retaining native descriptors."""
from collections.abc import Mapping
from hashlib import sha256
from struct import Struct, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import (LucaPakCodec, MAX_ARCHIVE, MAX_INDEX, MAX_MEMBER, _Entry, _Snapshot,
                                     _fail, _length)
from .loopers_pak import LoopersPak, HEADER, DESCRIPTOR

ID = 'vn_luca:little-busters-clear-art-pak'
CONFIG = {'variant': 'little-busters-clear-image-pak-v1'}
KNOWN = {(1,2),(3,1),(4,2)}
TYPE = {b'CZ0\0':'cz0', b'CZ1\0':'cz1', b'CZ3\0':'cz3',b'\x89PNG':'png'}
SHAPES={(419,30001,3),(266,1,0),(1910,10001,1),(325,1001,0),(106,3001,0),(97,55001,0),
        (170,32001,3),(1012,25001,3),(124,64001,2),(200,31001,3),(33,60000,2),(122,63000,2)}


class LittleBustersGraphics(LoopersPak):
    codec_id=ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            _fail('config','Select the exact clear Little Busters image PAK variant')

    def inspect(self,source,config):
        self.validate_config(config)
        length=_length(source)
        if not 2048<length<=MAX_ARCHIVE:
            _fail('bounds','Little Busters graphic PAK exceeds source range')
        at,count,base,block,subdir,a,b,c,n,flags=HEADER.unpack(self._read(source,0,HEADER.size))
        if (count,base,flags) not in SHAPES or n>2 or any((subdir,a,b,c)) or block!=2048 or not 2048<=at<=min(MAX_INDEX,length) or at%block:
            _fail('variant','Little Busters graphic PAK has unknown directory metadata')
        raw=self._read(source,0,at)
        end_desc=HEADER.size+n*DESCRIPTOR.size
        word=(end_desc+3)&~3
        table=word+4
        end_records=table+count*8
        end_directory=end_records+(count*12 if flags&1 else 0)
        name_word=unpack_from('<I',raw,word)[0]
        descriptors=sorted((DESCRIPTOR.unpack_from(raw,HEADER.size+i*DESCRIPTOR.size) for i in range(n)),key=lambda d:d[2])
        first=descriptors[0][2] if descriptors else at
        if (any(raw[end_desc:word]) or not end_directory<=first<=at
                or name_word!=(end_directory if flags&2 else 0)):
            _fail('bounds','Little Busters descriptor or name index crosses its native directory')
        last=first
        seen=set()
        for kind,width,offset in descriptors:
            if (kind,width) not in KNOWN or kind in seen or offset!=last or offset+width*count>at:
                _fail('variant','Unqualified Little Busters descriptor extent')
            seen.add(kind)
            last=offset+width*count
        if any(raw[last:]):
            _fail('variant','Unexpected Little Busters descriptor tail')
        result=[]
        names=set()
        cursor=end_directory
        for i in range(count):
            self._check()
            native_id=base+i
            if flags&2:
                end=raw.find(b'\0',cursor,min(first,cursor+160))
                if end<=cursor:
                    _fail('bounds','Little Busters directory name is unterminated')
                try:
                    name=raw[cursor:end].decode('utf-8','strict')
                except UnicodeError:
                    _fail('variant','Unexpected Little Busters directory name encoding')
                if not all(ch.isprintable() and ch not in '/\\:' for ch in name) or name in names:
                    _fail('variant','Unsafe or duplicate Little Busters native member name')
                cursor=end+1
                names.add(name)
            else:
                name=f'{native_id:05d}'
            units,size=unpack_from('<II',raw,table+i*8)
            offset=units*block
            if not at<=offset<length or not 1<=size<=min(MAX_MEMBER,length-offset):
                _fail('bounds','Little Busters graphic payload crosses its physical source')
            prefix=self._read(source,offset,min(size,36)); family=TYPE.get(prefix[:4],'opaque')
            if family.startswith('cz'):
                header,width,height,depth=unpack_from('<IHHH',prefix,4)
                if header not in(28,36) or not width or not height or depth not in (8,32):
                    _fail('variant','Unknown Little Busters CZ header')
                if flags&1 and raw[end_records+i*12:end_records+(i+1)*12]!=prefix[24:min(32,header)].ljust(12,b'\0'):
                    _fail('variant','Little Busters cropped image and native index disagree')
            elif family=='png' and prefix[:8]!=b'\x89PNG\r\n\x1a\n':
                _fail('variant','Invalid embedded PNG graphics header')
            key=f'member-{i:06d}'
            result.append(ArchiveMember(key,f'{family}/{name}',size,_Entry(offset,size,i,native_id)))
        if any(raw[cursor:first]):
            _fail('variant','Unknown bytes before Little Busters descriptor region')
        spans=sorted((item.state.offset,item.state.offset+item.size)for item in result)
        if any(a[1]>b[0]for a,b in zip(spans,spans[1:])):
            _fail('bounds','Little Busters native graphic payloads overlap')
        result=tuple(result)
        return ArchiveIndex(ID,result,_Snapshot(length,raw,sha256(raw).digest(),block,flags,False,result,table,None))

    def rebuild(self,source,index,replacements,output,config):
        canonical=self._checked(source,index,config)
        for key,replacement in replacements.items():
            member=canonical.member(key)
            family=member.name.split('/',1)[0]
            if family=='opaque':
                _fail('read_only','Nonimage Little Busters members remain immutable')
            original=self._read(source,member.state.offset,8)
            length=unpack_from('<I',original,4)[0] if family.startswith('cz') else 24
            if self._read(source,member.state.offset,length)!=self._read(replacement,0,length):
                _fail('variant','Preserve original Little Busters image geometry and native control bytes')
        return LucaPakCodec.rebuild(self,source,index,replacements,output,config)
