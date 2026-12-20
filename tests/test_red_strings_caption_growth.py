# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from struct import pack, pack_into, unpack_from
import pytest
from scriptneko.sdk import GameAssetError, encode_rgba_png
from plugins.vn_gamemaker_red_strings.caption_growth import Scope, prefix_facts, guard, rebuild
from plugins.vn_gamemaker_red_strings._native_txtr.growing_archive import GrowingArchive8, VARIANT
from plugins.vn_gamemaker_red_strings._native_txtr.strg_growth import strings


def fixture():
    raw=bytearray(b'FORM'+bytes(4))
    def chunk(tag,body):
        at=len(raw);raw.extend(tag+pack('<I',len(body))+body);return at
    gen=bytearray(60);gen[1]=15;pack_into('<4I',gen,44,1,0,0,505)
    chunk(b'GEN8',gen);chunk(b'SOND',pack('<I',0))
    code_at=len(raw)+8;record=code_at+8;data=record+20
    code=bytearray(pack('<II',1,record)+bytes(20))
    pack_into('<4I',code,12,20,0,8,0)
    code.extend(pack('<5I',0xc0060000,1,0x4565ffff,0xa0000002,0x9d050000))
    chunk(b'CODE',code)
    var=chunk(b'VARI',bytes(12)+pack('<5I',0,0xffffffff,0,0,0xffffffff)+pack('<5I',0,0xffffffff,1,1,data+8))
    chunk(b'FUNC',bytes(8))
    start=len(raw)+8;body=bytearray(pack('<I',4)+bytes(16));pointers=[]
    for i,value in enumerate((b'prototype',b'shaker',b'caption',b'owned_caption_Create_0')):
        p=start+len(body);pointers.append(p);pack_into('<I',body,4+i*4,p);body.extend(pack('<I',len(value))+value+b'\0')
    strg=chunk(b'STRG',body)
    pack_into('<I',raw,record,pointers[3]+4)
    pack_into('<I',raw,var+8+12,pointers[0]+4)
    pack_into('<I',raw,var+8+32,pointers[2]+4)
    start=len(raw)+8;body=bytearray(pack('<I',2)+bytes(24))
    for i in range(2):
        descriptor=start+12+i*8;pack_into('<I',body,4+i*4,descriptor)
        body.extend(bytes((-(start+len(body)))%128));pointer=start+len(body)
        pack_into('<II',body,descriptor-start,0,pointer)
        body.extend(encode_rgba_png(8,8,bytes((20+i,80,60,255))*64))
    body.extend(bytes((-(start+len(body)))%4));chunk(b'TXTR',body);chunk(b'AUDO',pack('<I',0));pack_into('<I',raw,4,len(raw)-8)
    scope=Scope(4,1,sha256(b'shaker').hexdigest(),strg,'',data+4,var+20)
    scope=replace(scope,prefix_mask_sha256=prefix_facts(bytes(raw),scope))
    return bytes(raw),scope


def test_counted_table_growth_preserves_all_old_ids_proto_metadata_and_code():
    raw,scope=fixture();before,old,operand=guard(raw,scope);assert operand==1
    assert rebuild(raw,b'shaker',scope)==raw
    result=rebuild(raw,'Owned shaker translation 日本語'.encode(),scope)
    fresh,values,operand=guard(result,scope)
    assert operand==4 and len(values)==5 and len(result)>len(raw)
    assert [v for _,v in values[:4]]==[v for _,v in old]
    assert values[-1][1]=='Owned shaker translation 日本語'.encode()
    assert unpack_from('<I',result,scope.variable_name_offset)[0]==values[0][0]+4
    assert result[old[0][0]+4:old[0][0]+14]==raw[old[0][0]+4:old[0][0]+14]
    assert result[scope.operand_offset-4:scope.operand_offset]==raw[scope.operand_offset-4:scope.operand_offset]
    assert [m.state.digest for m in fresh.members]==[m.state.digest for m in before.members]
    assert prefix_facts(result,scope)==prefix_facts(raw,scope)
    assert rebuild(result,values[-1][1],scope)==result
    again=rebuild(result,b'Another caption',scope);last,current,operand=guard(again,scope)
    assert len(current)==5 and operand==4 and current[1][1]==b'shaker' and current[-1][1]==b'Another caption'
    restored=rebuild(again,b'shaker',scope);assert guard(restored,scope)[1][-1][1]==b'shaker'


def test_unqualified_proto_reference_and_instruction_or_metadata_edits_refuse():
    raw,scope=fixture()
    bad=bytearray(raw);bad[scope.operand_offset-1]^=1
    with pytest.raises(GameAssetError):rebuild(bytes(bad),b'Changed',scope)
    bad=bytearray(raw);bad[30]^=1
    with pytest.raises(GameAssetError):rebuild(bytes(bad),b'Changed',scope)
    # Even a caller-supplied private review hash does not authorize a second
    # prototype pointer whose metadata role is unknown.
    _,records,_=guard(raw,scope);bad=bytearray(raw);pack_into('<I',bad,32,records[0][0]+4)
    changed_scope=replace(scope,prefix_mask_sha256=prefix_facts(bytes(bad),scope))
    with pytest.raises(GameAssetError):rebuild(bytes(bad),b'Changed',changed_scope)
    with pytest.raises(GameAssetError):rebuild(raw,b'bad\0caption',scope)
