# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from dataclasses import replace
from unittest import TestCase
from zlib import crc32
from struct import pack
from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container.rgba_promotion_storage import AppendUnityFSStorage
from plugins.vn_unity_container.bundle_textures import RangeReader
from plugins.vn_unity_container.extended_bundle import VARIANT
from plugins.vn_unity_container.lz4_block import literals
from tests.test_rewrite_unityfs import fixture

CFG={'variant':VARIANT}


class Owned2020Storage(AppendUnityFSStorage):
    qualified_unity_version='2020.3.30f1'


class Owned2022Storage(AppendUnityFSStorage):
    qualified_unity_version='2022.3.17f1'
    scope_formats=(8,)
    scope_flags=(0x243,)


class RgbaAppendStorageTests(TestCase):
    def test_private_large_resource_does_not_become_an_oversized_public_member(self):
        codec=Owned2020Storage();block_size=128*1024;size=257*1024**2;count=size//block_size
        # Valid LZ4: one zero literal, an overlapping zero match, five final
        # literals. The257MiB source occupies about1MiB; no giant fixture buffer.
        extension=block_size-1-5-19;extra=bytes([255])*(extension//255)+bytes([extension%255])
        encoded=b'\x1f\0\x01\0'+extra+b'\x50'+bytes(5)
        metadata=bytes(16)+pack('>i',count)+pack('>IIH',block_size,len(encoded),3)*count+pack('>i',1)+pack('>qqI',0,size,0)+b'CAB-owned.resS\0';stored=literals(metadata)
        prefix=b'UnityFS\0'+pack('>I',7)+b'5.x.x\0'+codec.qualified_unity_version.encode()+b'\0';field=len(prefix);prefix+=bytes(20);padding=bytes(-len(prefix)%16)
        raw=prefix+padding+stored+encoded*count;prefix=bytearray(prefix);prefix[field:field+20]=pack('>QIII',len(raw),len(stored),len(metadata),0x43);raw=bytes(prefix)+raw[len(prefix):]
        source=BytesIO(raw);index=codec.inspect(source,CFG);self.assertEqual(index.members,());self.assertEqual(codec.nodes(index)[0].size,size)
        out=BytesIO();codec.rebuild(source,index,{},out,CFG);self.assertEqual(out.getvalue(),raw)
        with self.assertRaises(GameAssetError):codec._inspect(source,CFG)

    def test_node_growth_preserves_old_packed_bytes_and_all_opaque_virtual_gaps(self):
        for cls,version,flags in ((Owned2020Storage,7,0),(Owned2022Storage,8,0x200)):
            for method in (0,3):
                codec=cls();first=b'CAB body with an owned immutable prefix'+bytes(range(256))*128;resource=b'Owned resource prefix'+bytes(range(256))*256
                raw=fixture([('CAB-owned',first),('CAB-owned.resS',resource),('opaque',b'untouched bytes')],format_version=version,engine=codec.qualified_unity_version,metadata_method=3,block_method=method,extra_flags=flags,chunk_size=4096)
                source=BytesIO(raw);index=codec.inspect(source,CFG);nodes=codec.nodes(index);empty=BytesIO();codec.rebuild(source,index,{},empty,CFG);self.assertEqual(empty.getvalue(),raw)
                equal=BytesIO();codec.rebuild(source,index,{nodes[1].key:BytesIO(resource)},equal,CFG);self.assertEqual(equal.getvalue(),raw)
                changed=first[:100]+b'NEWQA'+first[105:]+b'Native appended object';newresource=resource+b'Owned appended RGBA pixels'
                output=BytesIO();codec.rebuild(source,index,{nodes[0].key:BytesIO(changed),nodes[1].key:BytesIO(newresource)},output,CFG)
                fresh=codec.inspect(BytesIO(output.getvalue()),CFG);before=RangeReader(source,codec,index);after=RangeReader(BytesIO(output.getvalue()),codec,fresh)
                for offset in range(0,index.state.expanded,65536):self.assertEqual(after.read(offset,min(65536,index.state.expanded-offset)),before.read(offset,min(65536,index.state.expanded-offset)))
                for node,expected in zip(codec.nodes(fresh),(changed,newresource,b'untouched bytes'),strict=True):
                    actual=b''.join(after.read(node.state.offset+p,min(65536,node.size-p)) for p in range(0,node.size,65536));self.assertEqual(actual,expected)
                oldpacked=raw[index.state.data_start:index.state.data_end];self.assertEqual(output.getvalue()[fresh.state.data_start:fresh.state.data_start+len(oldpacked)],oldpacked)
                virtual=b''.join(after.read(p,min(65536,fresh.state.expanded-p)) for p in range(0,fresh.state.expanded,65536));self.assertEqual(codec.virtual_crc32(BytesIO(output.getvalue()),fresh,CFG),crc32(virtual))
                self.assertEqual(source.getvalue(),raw)

    def test_nonzero_opaque_hash_is_not_cleared_or_carried_into_changed_data(self):
        codec=Owned2020Storage();raw=fixture([('owned',b'Owned source')],format_version=7,engine=codec.qualified_unity_version,block_method=3,digest=b'X'*16)
        source=BytesIO(raw);index=codec.inspect(source,CFG);output=BytesIO();codec.rebuild(source,index,{},output,CFG);self.assertEqual(output.getvalue(),raw)
        output=BytesIO()
        with self.assertRaises(GameAssetError):codec.rebuild(source,index,{codec.nodes(index)[0].key:BytesIO(b'Owned changed source')},output,CFG)
        self.assertEqual(output.getvalue(),b'')

    def test_source_snapshot_wrong_scope_and_aliases_fail_closed(self):
        codec=Owned2020Storage();raw=fixture(format_version=7,engine=codec.qualified_unity_version,block_method=3);source=BytesIO(raw);index=codec.inspect(source,CFG)
        with self.assertRaises(GameAssetError):Owned2022Storage().inspect(BytesIO(raw),CFG)
        bad=replace(index,state=replace(index.state,packed_sha256=bytes(32)))
        with self.assertRaises(GameAssetError):codec.rebuild(source,bad,{},BytesIO(),CFG)
        with self.assertRaises(GameAssetError):codec.rebuild(source,index,{},source,CFG)
        with self.assertRaises(GameAssetError):codec.rebuild(source,index,{codec.nodes(index)[0].key:source},BytesIO(),CFG)

    def test_copied_original_blocks_are_reused_when_appending_a_changed_node(self):
        codec=Owned2020Storage();body=bytes(range(251))*2048
        raw=fixture([('owned',body)],format_version=7,engine=codec.qualified_unity_version,metadata_method=3,block_method=3,chunk_size=4096)
        source=BytesIO(raw);index=codec.inspect(source,CFG);output=BytesIO();codec.rebuild(source,index,{codec.nodes(index)[0].key:BytesIO(body+b'new rgba')},output,CFG);fresh=codec.inspect(BytesIO(output.getvalue()),CFG)
        packed_original=[raw[b.physical:b.physical+b.stored] for b in index.state.blocks]
        appended=[output.getvalue()[b.physical:b.physical+b.stored] for b in fresh.state.blocks[len(index.state.blocks):]]
        self.assertGreater(sum(block in packed_original for block in appended),100)
