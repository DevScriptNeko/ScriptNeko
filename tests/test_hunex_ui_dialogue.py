"""Owned UI tables test native pointer relocation and opaque-program retention."""
from dataclasses import replace
from struct import pack,pack_into,unpack_from
import pytest
from plugins.vn_hunex_pc.dialogue import envelope,split
from plugins.vn_hunex_pc.ui_dialogue import HeseUiTables,VARIANT
from scriptneko.sdk import FormatError

CONFIG={'variant':VARIANT}


def fixture():
    chars='ABcdef >'
    csb=b'CSB\0\0\0\1\0'+pack('<I',len(chars))+bytes(20)+b''.join(c.encode()+bytes(6-len(c.encode()))for c in chars)
    base=96;native=bytearray(base);native[:8]=b'HESE\0\0\1\0';pack_into('<II',native,8,base,2)
    native.extend(b'\x26\0\0\xa0\0\0\0\0')
    for ordinal,words in enumerate([(0x8000,0x8001,0x2c,0x8002),(0x8006,0x8007,0x8006)]):
        pack_into('<I',native,64+4*ordinal,len(native)-base)
        native.extend(b''.join(pack('<H',v)for v in[*words,0]))
    native.extend(bytes(-len(native)%32));return envelope(csb)+bytes(native)


def test_all_caption_runs_grow_with_exact_program_old_pool_and_controls():
    raw=fixture();codec=HeseUiTables();doc=codec.parse(raw,CONFIG)
    assert [u.source for u in doc.units]==['AB','c','>']
    assert codec.render(doc,{},CONFIG)==raw
    targets={u.key:u.source+' def'for u in doc.units}
    edited=codec.render(doc,targets,CONFIG);fresh=codec.parse(edited,CONFIG)
    assert {u.key:u.source for u in fresh.units}==targets
    prefix,old,glyphs=split(raw);newprefix,new,_=split(edited)
    assert prefix==newprefix
    assert new[:64]==old[:64]and new[72:len(old)]==old[72:]
    assert fresh.state.entries[0].tokens.count(0x2c)==1
    assert codec.render(fresh,{},CONFIG)==edited
    again=codec.render(fresh,{fresh.units[0].key:'AB'},CONFIG)
    assert codec.parse(again,CONFIG).units[0].source=='AB'


def test_shared_suffix_entry_is_preserved_when_parent_string_grows():
    raw=fixture();prefix,native,_=split(raw);native=bytearray(native)
    first=unpack_from('<I',native,64)[0]
    # Second entry points at the final "c" of the first newline-containing
    # string. Both terminate at the exact same native two-byte NUL.
    pack_into('<I',native,68,first+6)
    raw=prefix+bytes(native);codec=HeseUiTables();doc=codec.parse(raw,CONFIG)
    assert [u.source for u in doc.units]==['AB','c','c']
    out=codec.render(doc,{doc.units[0].key:'AB def'},CONFIG)
    fresh=codec.parse(out,CONFIG)
    assert [u.source for u in fresh.units]==['AB def','c','c']
    assert split(out)[1][68:72]==native[68:72]


@pytest.mark.parametrize('bad',['glyph','newline','empty','key','units','state','unknown-control','pointer','padding'])
def test_ui_rejects_unsafe_targets_and_unknown_native_layout(bad):
    codec=HeseUiTables();raw=fixture();doc=codec.parse(raw,CONFIG);targets={}
    if bad=='glyph':targets[doc.units[0].key]='Ω'
    elif bad=='newline':targets[doc.units[0].key]='A\nB'
    elif bad=='empty':targets[doc.units[0].key]=''
    elif bad=='key':targets['missing']='AB'
    elif bad=='units':doc=replace(doc,units=(replace(doc.units[0],speaker='forged'),*doc.units[1:]))
    elif bad=='state':doc=replace(doc,state=replace(doc.state,digest=bytes(32)))
    else:
        prefix,native,_=split(raw);native=bytearray(native)
        if bad=='unknown-control':pack_into('<H',native,104,0x2d)
        elif bad=='pointer':pack_into('<I',native,64,0xffffffff)
        elif bad=='padding':native[72]=1
        with pytest.raises(FormatError):codec.parse(prefix+bytes(native),CONFIG)
        return
    with pytest.raises(FormatError):codec.render(doc,targets,CONFIG)
