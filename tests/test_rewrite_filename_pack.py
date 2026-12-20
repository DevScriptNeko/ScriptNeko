# SPDX-License-Identifier: GPL-3.0-only
"""Owned plain Filename/Pack fixtures; no original game bytes."""
from io import BytesIO
from pathlib import Path
from dataclasses import replace
from types import MappingProxyType
import struct,tempfile,unittest
from unittest.mock import patch
from plugins.vn_filename_texture.archive import FilenameArchiveCodec,CONFIG,COLLISION_CONFIG
from scriptneko.sdk import Cancellation,GameAssetError,PluginError

def fixture(files=None):
    files=files if files is not None else [('Images/Łódź.tex',b'Owned first'),('opaque.bin',b'Owned second')]
    names=bytearray(4*len(files))
    for i,(name,_) in enumerate(files):struct.pack_into('<I',names,4*i,len(names));names.extend(name.encode('utf-8')+b'\0')
    data=bytearray(b'Filename'+b' '*12+struct.pack('<I',24+len(names))+names);data.extend(bytes((-len(data))%8));pack=len(data)
    data.extend(b'Pack'+b' '*16+struct.pack('<II',28+8*len(files),len(files))+bytes(8*len(files)));data.extend(bytes((-len(data))%8))
    for i,(_,value) in enumerate(files):
        struct.pack_into('<II',data,pack+28+8*i,len(data),len(value));data.extend(value);data.extend(bytes((-len(data))%8))
    data.extend(b'Owned opaque native tail');return bytes(data)

class FilenamePackTests(unittest.TestCase):
    def setUp(self):self.codec=FilenameArchiveCodec()
    def test_empty_equal_and_changed_append_preserve_names_body_and_unselected(self):
        raw=fixture();source=BytesIO(raw);index=self.codec.inspect(source,CONFIG)
        self.assertEqual([m.name for m in index.members],['Images/Łódź.tex','opaque.bin'])
        for value in (None,b'Owned first',b'X',b'',b'Owned longer replacement'):
            replacements={} if value is None else {index.members[0].key:BytesIO(value)}
            output=BytesIO();self.codec.rebuild(source,index,replacements,output,CONFIG);result=output.getvalue()
            if value in (None,b'Owned first'):self.assertEqual(result,raw);continue
            self.assertEqual(len(result)%8,0);base=len(index.state.metadata);self.assertEqual(result[base:len(raw)],raw[base:])
            pack=(struct.unpack_from('<I',raw,20)[0]+7)//8*8;self.assertEqual(result[:pack+28],raw[:pack+28])
            updated=self.codec.inspect(BytesIO(result),CONFIG)
            self.assertEqual(updated.members[1],index.members[1]);self.assertEqual(updated.members[1].state,index.members[1].state)
            for member,expected in zip(updated.members,(value,b'Owned second')):
                sink=BytesIO();self.codec.read_member(BytesIO(result),updated,member.key,sink,CONFIG);self.assertEqual(sink.getvalue(),expected)

    def test_malformed_counts_name_pointers_paths_offsets_and_overlap(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG);pack=(struct.unpack_from('<I',raw,20)[0]+7)//8*8
        cases=[b'',raw[:55],b'X'+raw[1:],fixture([('../unsafe',b'Own')]),fixture([('dup',b'Own'),('DUP',b'Other')])]
        for offset,value in ((20,0xffffffff),(24,0),(pack+24,100001),(pack+20,99999),(pack+28,0),(pack+36,index.members[0].state.offset)):
            mutated=bytearray(raw);struct.pack_into('<I',mutated,offset,value);cases.append(bytes(mutated))
        for value in cases:
            with self.subTest(value=value[:24]),self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(value),CONFIG)
        with self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(raw),{})

    def test_header_conflict_stops_before_pack_or_directory_read(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG);reads=[]
        class Source(BytesIO):
            def read(self,count=-1):reads.append((self.tell(),count));return super().read(count)
        changed=bytearray(raw);struct.pack_into('<I',changed,20,0xffffffff)
        with self.assertRaises(GameAssetError):self.codec.read_member(Source(changed),index,index.members[0].key,BytesIO(),CONFIG)
        self.assertEqual(reads,[(0,24)])

    def test_public_private_lookup_and_cache_alias_forgeries(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG)
        for state in (replace(index.state,size=float(index.state.size)),replace(index.state,entries=tuple((n,float(o),z) for n,o,z in index.state.entries))):
            with self.assertRaises(GameAssetError):self.codec.rebuild(BytesIO(raw),replace(index,state=state),{},BytesIO(),CONFIG)
        object.__setattr__(index.members[0].state,'offset',0)
        with self.assertRaises(GameAssetError):self.codec.read_member(BytesIO(raw),index,index.members[0].key,BytesIO(),CONFIG)
        fresh=self.codec.inspect(BytesIO(raw),CONFIG);self.assertNotEqual(fresh.members[0].state.offset,0)
        object.__setattr__(fresh,'_members_by_key',MappingProxyType({m.key:fresh.members[1] for m in fresh.members}))
        with self.assertRaises(GameAssetError):self.codec.rebuild(BytesIO(raw),fresh,{},BytesIO(),CONFIG)

    def test_output_callbacks_cannot_redirect_snapshot_or_multichunk_seek(self):
        value=b'Owned patterned data '*6000;raw=fixture([('owned.bin',value),('opaque.bin',b'Other')]);source=BytesIO(raw);index=self.codec.inspect(source,CONFIG)
        member=index.members[0];old=member.state.offset
        class Output(BytesIO):
            def write(self,block):
                object.__setattr__(member.state,'offset',old if block else index.members[1].state.offset)
                source.seek(0);return super().write(block)
        output=Output();self.codec.read_member(source,index,member.key,output,CONFIG);self.assertEqual(output.getvalue(),value)

    def test_same_file_handle_aliases_cache_bounds_and_cancellation(self):
        raw=fixture()
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'owned.pck';path.write_bytes(raw)
            with path.open('rb') as source,path.open('rb') as replacement:
                index=self.codec.inspect(source,CONFIG)
                with self.assertRaises(GameAssetError):self.codec.rebuild(source,index,{index.members[0].key:replacement},BytesIO(),CONFIG)
        for key in ('a','b','c'):self.codec.inspect(BytesIO(fixture([(key,b'Owned')])),CONFIG)
        self.assertEqual(len(self.codec._cache),2);self.assertLessEqual(self.codec._cache_bytes,32*1024**2)
        self.codec.cancellation=Cancellation(lambda:True)
        with self.assertRaises(PluginError):self.codec.inspect(BytesIO(raw),CONFIG)

    def test_explicit_collision_projection_keeps_native_names_and_avoids_reserved_root(self):
        raw=fixture([('same.tex',b'First'),('SAME.tex',b'Second'),('__filename_ordinals_000000__/member-000000/same.tex',b'Unique')])
        source=BytesIO(raw);index=self.codec.inspect(source,COLLISION_CONFIG)
        self.assertEqual(index.members[0].name,'__filename_ordinals_000001__/member-000000/same.tex')
        self.assertEqual(index.members[1].name,'__filename_ordinals_000001__/member-000001/SAME.tex')
        with self.assertRaises(GameAssetError):self.codec.inspect(source,CONFIG)
        noop=BytesIO();self.codec.rebuild(source,index,{},noop,COLLISION_CONFIG);self.assertEqual(noop.getvalue(),raw)
        changed=BytesIO();self.codec.rebuild(source,index,{index.members[1].key:BytesIO(b'Changed second')},changed,COLLISION_CONFIG)
        updated=self.codec.inspect(BytesIO(changed.getvalue()),COLLISION_CONFIG)
        pack=(struct.unpack_from('<I',raw,20)[0]+7)//8*8
        self.assertEqual(changed.getvalue()[:pack+28],raw[:pack+28])
        for member,expected in zip(updated.members,(b'First',b'Changed second',b'Unique')):
            sink=BytesIO();self.codec.read_member(BytesIO(changed.getvalue()),updated,member.key,sink,COLLISION_CONFIG);self.assertEqual(sink.getvalue(),expected)

if __name__=='__main__':unittest.main()
