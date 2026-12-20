# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed four-callsite string-ID isolation; no instruction execution."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import struct
from ._native_txtr.growing_archive import GrowingArchive8, VARIANT, MAX_FILE
from ._native_txtr.strg_growth import strings, rebuild as change_strings
from ._native_txtr.prefix_wire import require


@dataclass(frozen=True)
class Slot:
    key: str
    control_id: int
    control_sha256: str
    operand_offset: int


@dataclass(frozen=True)
class Scope:
    original_count: int
    prefix_size: int
    prefix_mask_sha256: str
    variable_name_offsets: tuple
    slots: tuple


def prefix_facts(raw, scope):
    value=bytearray(raw[:scope.prefix_size])
    for at in (4,*scope.variable_name_offsets,*(s.operand_offset for s in scope.slots)):
        require(0<=at<=len(value)-4,'scope','Native caption field exceeds reviewed metadata')
        value[at:at+4]=bytes(4)
    return sha256(value).hexdigest()


def guard(raw, scope):
    require(type(raw) is bytes and type(scope) is Scope and len(scope.slots)==4
            and len(scope.variable_name_offsets)==2,'scope','Expected four reviewed callsites and two typed prototype records')
    require(prefix_facts(raw,scope)==scope.prefix_mask_sha256,'source','Native program or metadata differs from reviewed four-callsite scope')
    index=GrowingArchive8().inspect(BytesIO(raw),{'variant':VARIANT});records=strings(raw,index)
    count=scope.original_count;expanded=len(records)==count+4
    require(len(records) in (count,count+4) and index.state.chunks[-3][1]==scope.prefix_size,
            'source','Native counted string directory is outside original/four-slot states')
    vari=next((c for c in index.state.chunks if c[0]=='VARI'),None)
    require(vari is not None and scope.variable_name_offsets==(vari[2]+12,vari[2]+32),
            'scope','Relocations must be the first two typed VARI.Name fields')
    prefix=raw[:scope.prefix_size]
    def refs(value):
        needle=struct.pack('<I',value);result=[];at=0
        while True:
            at=prefix.find(needle,at)
            if at<0:return result
            result.append(at);at+=1
    for identity,expected in enumerate((b'prototype',b'@@array@@')):
        pointer,value=records[identity];field=scope.variable_name_offsets[identity]
        require(value==expected and struct.unpack_from('<5I',raw,field)==(pointer+4,0xffffffff,identity,0,0xffffffff),
                'identity','Typed native prototype identity changed')
        require(refs(pointer)==[] and refs(pointer+4)==[field]
                and sum(p==pointer for p,_ in records)==1,'identity','Unqualified prototype reference or alias remains')
    strg=index.state.chunks[-3];original_end=strg[2]+4+count*4
    if not expanded:
        require(records[0][0]==original_end and records[1][0]==records[0][0]+14
                and all(p>=original_end+28 for p,_ in records[2:]),
                'layout','Four slots would overlap an unqualified old record')
    else:
        require(all(p>=original_end+16 for p,_ in records),'layout','Expanded table overlaps a native string record')
    identities={}
    for ordinal,slot in enumerate(scope.slots):
        require(type(slot) is Slot and 0<=slot.control_id<count and
                sha256(records[slot.control_id][1]).hexdigest()==slot.control_sha256,
                'control','Original shared display/control key changed')
        require(struct.unpack_from('<I',raw,slot.operand_offset-4)[0]==0xc0060000,
                'instruction','Reviewed callsite is not an ordinary PushString')
        identity,=struct.unpack_from('<I',raw,slot.operand_offset)
        require(identity==slot.control_id or expanded and identity==count+ordinal,
                'instruction','Unapproved string resource operand at reviewed callsite')
        if expanded and identity==slot.control_id:
            require(records[count+ordinal][1]==records[slot.control_id][1],
                    'control','Unused isolated string slot differs from original display/control value')
        identities[slot.key]=identity
    return index,records,identities


def rebuild(raw, targets, scope):
    index,records,identities=guard(raw,scope);slots={s.key:s for s in scope.slots};count=scope.original_count
    require(type(targets) is dict and not set(targets)-set(slots),'mapping','Unknown isolated native caption callsite')
    effective={}
    for key,value in targets.items():
        require(type(value) is bytes and 0<len(value)<=1024**2 and b'\0' not in value,'literal','Invalid bounded isolated caption')
        try:value.decode('utf8','strict')
        except UnicodeError:require(False,'encoding','Isolated caption is not UTF-8')
        if value!=records[identities[key]][1]:effective[key]=value
    if not effective:return raw
    if len(records)==count+4:
        changes={count+i:effective[s.key] for i,s in enumerate(scope.slots) if s.key in effective}
        value=bytearray(change_strings(raw,changes,selected_ids=tuple(range(count,count+4))))
        for i,s in enumerate(scope.slots):
            if s.key in effective:struct.pack_into('<I',value,s.operand_offset,count+i)
        result=bytes(value);guard(result,scope);return result
    strg,txtr,audio=index.state.chunks[-3:];prefix=bytearray(raw[:txtr[1]]);appended=bytearray();pointers=[]
    values=[records[i][1] for i in (0,1)]+[effective.get(s.key,records[s.control_id][1]) for s in scope.slots]
    for value in values:
        appended.extend(bytes((-(txtr[1]+len(appended)))%4));pointers.append(txtr[1]+len(appended))
        appended.extend(struct.pack('<I',len(value))+value+b'\0')
    appended.extend(bytes((-len(appended))%128));delta=len(appended)
    require(len(raw)+delta<=MAX_FILE,'limit','Four-slot native extension exceeds512MiB')
    struct.pack_into('<I',prefix,strg[2],count+4)
    for i in (0,1):
        struct.pack_into('<I',prefix,strg[2]+4+i*4,pointers[i])
        struct.pack_into('<I',prefix,scope.variable_name_offsets[i],pointers[i]+4)
    new_table=strg[2]+4+count*4
    for i,s in enumerate(scope.slots):
        struct.pack_into('<I',prefix,new_table+i*4,pointers[i+2])
        if s.key in effective:struct.pack_into('<I',prefix,s.operand_offset,count+i)
    struct.pack_into('<I',prefix,strg[1]+4,strg[3]-strg[2]+delta);struct.pack_into('<I',prefix,4,len(raw)+delta-8)
    textures=bytearray(raw[txtr[1]:audio[1]]);texture_count,=struct.unpack_from('<I',textures,8)
    for i in range(texture_count):
        at=12+i*4;descriptor,=struct.unpack_from('<I',textures,at);struct.pack_into('<I',textures,at,descriptor+delta)
        cell=descriptor-txtr[1]+4;pointer,=struct.unpack_from('<I',textures,cell);struct.pack_into('<I',textures,cell,pointer+delta)
    tail=bytearray(raw[audio[1]:]);audio_count,=struct.unpack_from('<I',tail,8)
    for i in range(audio_count):
        at=12+i*4;pointer,=struct.unpack_from('<I',tail,at);struct.pack_into('<I',tail,at,pointer+delta)
    result=bytes(prefix+appended+textures+tail);fresh,after,new_ids=guard(result,scope)
    require(tuple(v for _,v in after[:count])==tuple(v for _,v in records),
            'identity','Four-slot extension changed an original string ID/value')
    require(all(after[new_ids[k]][1]==v for k,v in effective.items()),'identity','Fresh isolated captions differ from targets')
    require(tuple((m.key,m.name,m.state.digest) for m in fresh.members)==tuple((m.key,m.name,m.state.digest) for m in index.members),
            'image','Caption isolation changed a native atlas')
    before=bytearray(raw[:txtr[1]]);current=bytearray(result[:txtr[1]])
    allowed=(4,strg[1]+4,strg[2],strg[2]+4,strg[2]+8,*scope.variable_name_offsets,
             *(new_table+i*4 for i in range(4)),*(s.operand_offset for s in scope.slots))
    for at in allowed:before[at:at+4]=current[at:at+4]=bytes(4)
    require(before==current,'metadata','Caption isolation changed unapproved native bytes')
    old_audio=bytearray(raw[audio[1]:]);new_audio=bytearray(result[fresh.state.chunks[-1][1]:])
    for i in range(audio_count):old_audio[12+i*4:16+i*4]=new_audio[12+i*4:16+i*4]=bytes(4)
    require(old_audio==new_audio,'audio','Caption isolation changed opaque audio payloads/gaps')
    return result
