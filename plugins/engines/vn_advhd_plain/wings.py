# SPDX-License-Identifier: GPL-3.0-only
"""Qualify five specific Steam PNAP containers without changing general WillV2 rules."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import WillV2PnapArchiveCodec, PNAP_VARIANT, CHUNK, MAX_PREPARED, fail, length
from .pnap import _layout, MAX_NATIVE

CONFIG={'variant':'imhhw-steam-3759804-grouped-pnap-v1'}
BASE={'variant':PNAP_VARIANT}
EMPTY=sha256(b'').hexdigest()
SPECIAL={
    'huusya01B.pna':(80,40,EMPTY),
    'huusya02B.pna':(100,40,EMPTY),
    'Sys_Log.pna':(26,26,'ea4df858230e50f14819d7104dc433608dba5633ad26067b0fdc0b135dff04b3'),
    'Sys_MessageWindow_N.pna':(79,79,'791245d860c6129c6ca57022e374e37222470c7a2abafd7528e6f8ddd35b38c5'),
    'Sys_Preview.pna':(1,1,'03e0527c6337843f9671cd02db19c84f27c0c9e1ddfb59e1c3e47bf479bdd500'),
}


def check(condition):
    if not condition:
        fail('variant','Expected the pinned PNAP layout, layer geometry and unchanged opaque suffix')


def split(raw, spec):
    count,stride,digest=spec
    table_end=20+count*40
    check(type(raw) is bytes and table_end<=len(raw)<=MAX_NATIVE and raw[:4]==b'PNAP')
    check(unpack_from('<I',raw,4)[0]==12+44*count and unpack_from('<I',raw,16)[0]==count)
    cursor=table_end
    parts=[]
    for start in range(0,count,stride):
        size=min(stride,count-start)
        header=bytearray(raw[:20])
        pack_into('<I',header,4,12+44*size)
        pack_into('<I',header,16,size)
        rows=raw[20+40*start:20+40*(start+size)]
        end=cursor+sum(unpack_from('<I',rows,40*i+36)[0] for i in range(size))
        check(end<=len(raw))
        body=bytes(header)+rows+raw[cursor:end]
        _layout(body)
        parts.append(body)
        cursor=end
    check(sha256(raw[cursor:]).hexdigest()==digest)
    return parts,raw[cursor:]


def merge(raw,spec,changes):
    parts,tail=split(raw,spec)
    check(set(changes)<=set(range(len(parts))))
    headers=[]
    bodies=[]
    for i,base in enumerate(parts):
        target=changes.get(i,base)
        check(base[:20]==target[:20])
        before,after=_layout(base),_layout(target)
        check([(x.ordinal,x.width,x.height) for x in before]==[(x.ordinal,x.width,x.height) for x in after])
        end=20+40*unpack_from('<I',base,16)[0]
        check(all(base[j:j+36]==target[j:j+36] for j in range(20,end,40)))
        headers.append(target[20:end])
        bodies.append(target[end:])
    result=raw[:20]+b''.join(headers)+b''.join(bodies)+tail
    check(split(result,spec)==([changes.get(i,v) for i,v in enumerate(parts)],tail))
    return result


class WingsArchive:
    codec_id='vn_advhd_plain:wings-grouped-pnap'
    version='1.0.0'
    api_version=1
    can_write=True

    def __init__(self):
        self.base=WillV2PnapArchiveCodec()

    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CONFIG)

    def inspect(self,source,config):
        self.validate_config(config)
        index=self.base.inspect(source,BASE)
        members=[]
        found=set()
        for member in index.members:
            if member.name not in SPECIAL:
                members.append(member)
                continue
            found.add(member.name)
            stream=BytesIO()
            self.base.read_member(source,index,member.key,stream,BASE)
            parts,_=split(stream.getvalue(),SPECIAL[member.name])
            for i,part in enumerate(parts):
                key=f'{member.key}-g{i}'
                name=member.name if len(parts)==1 else f'{member.name[:-4]}-part-{i+1}.pna'
                members.append(ArchiveMember(key,name,len(part)))
        check(found in ({'huusya01B.pna','huusya02B.pna'},set(SPECIAL)-{'huusya01B.pna','huusya02B.pna'}))
        return ArchiveIndex(self.codec_id,tuple(members),index)

    def read_member(self,source,index,key,output,config):
        self.validate_config(config)
        check(type(index) is ArchiveIndex and index.codec_id==self.codec_id and type(key) is str)
        original,_,suffix=key.partition('-g')
        native=index.state
        if original==key:
            check(native.member(original).name not in SPECIAL)
            return self.base.read_member(source,native,key,output,BASE)
        self.base.output(source,output)
        stream=BytesIO()
        self.base.read_member(source,native,original,stream,BASE)
        member=native.member(original)
        check(member.name in SPECIAL and suffix in ('0','1','2'))
        parts,_=split(stream.getvalue(),SPECIAL[member.name])
        check(int(suffix)<len(parts))
        part=parts[int(suffix)]
        check(len(part)==index.member(key).size)
        emit=self.base.emitter(output)
        for pos in range(0,len(part),CHUNK):
            emit(part[pos:pos+CHUNK])

    def rebuild(self,source,index,replacements,output,config):
        current=self.inspect(source,config)
        check(current==index and self.base.public(current.state)==self.base.public(index.state))
        check(isinstance(replacements,Mapping) and set(replacements)<={m.key for m in current.members})
        changes={}
        batches={}
        total=0
        for key,stream in replacements.items():
            parent,_,suffix=key.partition('-g')
            if not suffix:
                changes[key]=stream
                continue
            size=length(stream)
            total+=size
            check(0<size<=MAX_NATIVE and total<=MAX_PREPARED)
            batches.setdefault(parent,{})[int(suffix)]=self.base.read(stream,0,size)
        for key,parts in batches.items():
            member=current.state.member(key)
            stream=BytesIO()
            self.base.read_member(source,current.state,key,stream,BASE)
            changes[key]=BytesIO(merge(stream.getvalue(),SPECIAL[member.name],parts))
        self.base.rebuild(source,current.state,changes,output,BASE)

