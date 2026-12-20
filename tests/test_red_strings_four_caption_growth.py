# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from struct import pack,pack_into,unpack_from
import pytest
from scriptneko.sdk import GameAssetError,encode_rgba_png
from plugins.vn_gamemaker_red_strings.caption_group_growth import Scope,Slot,prefix_facts,guard,rebuild


def fixture():
    raw=bytearray(b'FORM'+bytes(4))
    def chunk(tag,body):
        at=len(raw);raw.extend(tag+pack('<I',len(body))+body);return at
    gen=bytearray(60);gen[1]=15;pack_into('<4I',gen,44,1,0,0,505)
    chunk(b'GEN8',gen);chunk(b'SOND',pack('<I',0))
    code_at=len(raw)+8;record=code_at+8;data=record+20
    code=bytearray(pack('<II',1,record)+bytes(20));pack_into('<4I',code,12,68,0,8,0)
    for identity in range(2,6):code.extend(pack('<4I',0xc0060000,identity,0x4565ffff,0xa0000002))
    code.extend(pack('<I',0x9d050000));chunk(b'CODE',code)
    var=chunk(b'VARI',bytes(12)+pack('<5I',0,0xffffffff,0,0,0xffffffff)+pack('<5I',0,0xffffffff,1,0,0xffffffff))
    chunk(b'FUNC',bytes(8));start=len(raw)+8;body=bytearray(pack('<I',8)+bytes(32));pointers=[]
    values=(b'prototype',b'@@array@@',b'shaker',b'CTO',b'COO',b'CEO',b'caption',b'owned_Create_0')
    for i,value in enumerate(values):
        pointer=start+len(body);pointers.append(pointer);pack_into('<I',body,4+i*4,pointer)
        body.extend(pack('<I',len(value))+value+b'\0')
    strg=chunk(b'STRG',body);pack_into('<I',raw,record,pointers[7]+4)
    for i in (0,1):pack_into('<I',raw,var+20+i*20,pointers[i]+4)
    start=len(raw)+8;body=bytearray(pack('<I',2)+bytes(24))
    for i in range(2):
        descriptor=start+12+i*8;pack_into('<I',body,4+i*4,descriptor)
        body.extend(bytes((-(start+len(body)))%128));pointer=start+len(body)
        pack_into('<II',body,descriptor-start,0,pointer)
        body.extend(encode_rgba_png(8,8,bytes((20+i,80,60,255))*64))
    body.extend(bytes((-(start+len(body)))%4));chunk(b'TXTR',body);chunk(b'AUDO',pack('<I',0));pack_into('<I',raw,4,len(raw)-8)
    slots=tuple(Slot(f'caption-{i}',i+2,sha256(values[i+2]).hexdigest(),data+i*16+4) for i in range(4))
    scope=Scope(8,strg,'',(var+20,var+40),slots);scope=replace(scope,prefix_mask_sha256=prefix_facts(bytes(raw),scope))
    return bytes(raw),scope


def test_four_slots_preserve_all_control_ids_and_typed_metadata_native_fresh():
    raw,scope=fixture();index,old,ids=guard(raw,scope)
    assert rebuild(raw,{},scope)==raw
    targets={s.key:(f'Owned translated caption {i} 日本語').encode() for i,s in enumerate(scope.slots)}
    result=rebuild(raw,targets,scope);fresh,new,ids=guard(result,scope)
    assert len(new)==12 and [v for _,v in new[:8]]==[v for _,v in old]
    assert all(new[ids[k]][1]==v for k,v in targets.items())
    assert prefix_facts(raw,scope)==prefix_facts(result,scope)
    assert [m.state.digest for m in index.members]==[m.state.digest for m in fresh.members]
    assert rebuild(result,targets,scope)==result
    again=rebuild(result,{'caption-2':b'Another title'},scope);_,last,last_ids=guard(again,scope)
    assert len(last)==12 and last[last_ids['caption-2']][1]==b'Another title' and last[4][1]==b'COO'


def test_partial_first_edit_does_not_retarget_other_code_operands_and_later_edits_work():
    raw,scope=fixture();result=rebuild(raw,{'caption-0':b'Owned shaker'},scope)
    _,records,ids=guard(result,scope);assert ids=={'caption-0':8,'caption-1':3,'caption-2':4,'caption-3':5}
    for slot in scope.slots[1:]:assert result[slot.operand_offset:slot.operand_offset+4]==raw[slot.operand_offset:slot.operand_offset+4]
    again=rebuild(result,{'caption-3':b'Owned CEO'},scope);_,records,ids=guard(again,scope)
    assert ids['caption-3']==11 and records[11][1]==b'Owned CEO' and records[5][1]==b'CEO'
    bad=bytearray(raw);bad[scope.slots[2].operand_offset-1]^=1
    with pytest.raises(GameAssetError):rebuild(bytes(bad),{'caption-0':b'Changed'},scope)
    with pytest.raises(GameAssetError):rebuild(raw,{'unknown':b'Changed'},scope)


def test_second_prototype_untyped_alias_refuses_even_with_private_prefix_pin():
    raw,scope=fixture();_,records,_=guard(raw,scope);bad=bytearray(raw);pack_into('<I',bad,32,records[1][0]+4)
    changed=replace(scope,prefix_mask_sha256=prefix_facts(bytes(bad),scope))
    with pytest.raises(GameAssetError):guard(bytes(bad),changed)
