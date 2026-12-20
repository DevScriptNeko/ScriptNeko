# SPDX-License-Identifier: GPL-3.0-only
"""Owned NKNOEVL fixtures; no original game resources or external executables."""
from dataclasses import replace
from io import BytesIO
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
import struct
import json
import tempfile
import unittest
from unittest.mock import patch
import zlib

from tests.profile_paths import plugin_path
from plugins.vn_nknoevl.archive import NKArchiveCodec,CONFIG,MAGIC
from scriptneko.sdk import Cancellation,GameAssetError,PluginError,PluginContext,NativePackageContext,profile_from_dict,encode_rgba_png,decode_png_rgba

def fixture(files=None):
    files=files if files is not None else [('Images\\owned.bin',b'Owned first'),('opaque.bin',b'Owned second')]
    body=bytearray(MAGIC+b'Owned opaque native header');directory=bytearray()
    def text(value):return struct.pack('<I',len(value))+value
    directory.extend(text(b'Owned package label'));directory.extend(struct.pack('<I',len(files)))
    for name,data in files:
        stored=zlib.compress(data);directory.extend(text(name.encode('utf-8')))
        directory.extend(struct.pack('<III',(~len(body))&0xffffffff,len(data),(~len(stored))&0xffffffff));body.extend(stored)
    pointer=len(body);body.extend(directory);body.extend(struct.pack('<I',(~pointer)&0xffffffff));return bytes(body)

class NKTests(unittest.TestCase):
    def setUp(self):self.codec=NKArchiveCodec()

    def test_native_names_unicode_order_empty_and_equal_noop(self):
        raw=fixture([('Images\\Łódź.png',b'Owned pixels'),('empty.bin',b'')]);source=BytesIO(raw);index=self.codec.inspect(source,CONFIG)
        self.assertEqual([m.name for m in index.members],['Images/Łódź.png','empty.bin'])
        for member,expected in zip(index.members,(b'Owned pixels',b'')):
            out=BytesIO();self.codec.read_member(source,index,member.key,out,CONFIG);self.assertEqual(out.getvalue(),expected)
        for replacements in ({},{index.members[0].key:BytesIO(b'Owned pixels')}):
            out=BytesIO();self.codec.rebuild(source,index,replacements,out,CONFIG);self.assertEqual(out.getvalue(),raw)

    def test_changed_native_member_preserves_complete_old_file_and_other_records(self):
        raw=fixture();source=BytesIO(raw);index=self.codec.inspect(source,CONFIG)
        for value in (b'X',b'',b'Owned much longer replacement'):
            out=BytesIO();self.codec.rebuild(source,index,{index.members[0].key:BytesIO(value)},out,CONFIG)
            changed=out.getvalue();self.assertEqual(changed[:len(raw)],raw)
            updated=self.codec.inspect(BytesIO(changed),CONFIG)
            self.assertEqual(updated.members[1],index.members[1]);self.assertEqual(updated.members[1].state,index.members[1].state)
            for old,new in zip(index.state.entries,updated.state.entries):
                self.assertEqual(old[0],new[0])
            for member,expected in zip(updated.members,(value,b'Owned second')):
                data=BytesIO();self.codec.read_member(BytesIO(changed),updated,member.key,data,CONFIG);self.assertEqual(data.getvalue(),expected)
        self.assertEqual(source.getvalue(),raw)

    def test_malformed_native_directory_paths_collisions_and_overlap(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG)
        cases=[b'',raw[:18],b'X'+raw[1:],raw[:-4]+bytes(4),raw[:-5],
               fixture([('../unsafe',b'Own')]),fixture([('dup',b'Own'),('DUP',b'Other')]),fixture([('a/b',b'Own')])]
        metadata=bytearray(raw);second=index.state.entries[1][4]+index.state.index_offset
        struct.pack_into('<I',metadata,second,(~index.state.entries[0][1])&0xffffffff);cases.append(bytes(metadata))
        for data in cases:
            with self.subTest(data=data[:20]),self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(data),CONFIG)
        with self.assertRaises(GameAssetError):self.codec.inspect(BytesIO(raw),{})

    def test_strict_zlib_checksum_size_truncation_and_trailing(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG);entry=index.state.entries[0];_,offset,stored,_,_=entry
        changed=bytearray(raw);changed[offset+stored-1]^=1
        for data in (bytes(changed),raw[:offset]+bytes(stored)+raw[offset+stored:]):
            idx=self.codec.inspect(BytesIO(data),CONFIG)
            with self.assertRaises(GameAssetError):self.codec.read_member(BytesIO(data),idx,idx.members[0].key,BytesIO(),CONFIG)
        from io import BytesIO as Buffer
        for encoded,amount in ((zlib.compress(b'Own')+b'X',3),(zlib.compress(b'Own')[:-1],3),(zlib.compress(b'Owned'),3),(zlib.compress(b'Own'),4)):
            with self.assertRaises(GameAssetError):self.codec.inflate(Buffer(encoded),0,len(encoded),amount)

    def test_forged_public_private_and_lookup_snapshots_fail(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG)
        states=(replace(index.state,size=float(index.state.size)),replace(index.state,index_offset=True),
                replace(index.state,entries=tuple((name,float(offset),stored,amount,fields) for name,offset,stored,amount,fields in index.state.entries)))
        for state in states:
            with self.assertRaises(GameAssetError):self.codec.rebuild(BytesIO(raw),replace(index,state=state),{},BytesIO(),CONFIG)
        member=replace(index.members[0],name='other.bin');forged=replace(index,members=(member,index.members[1]))
        with self.assertRaises(GameAssetError):self.codec.read_member(BytesIO(raw),forged,member.key,BytesIO(),CONFIG)
        object.__setattr__(index,'_members_by_key',MappingProxyType({m.key:index.members[-1] for m in index.members}))
        with self.assertRaises(GameAssetError):self.codec.rebuild(BytesIO(raw),index,{},BytesIO(),CONFIG)

    def test_cache_primitive_alias_isolation_fresh_literal_metadata_and_bounds(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG)
        object.__setattr__(index.state,'entries',())
        fresh=self.codec.inspect(BytesIO(raw),CONFIG);self.assertEqual(len(fresh.members),2)
        for name in ('first','second','third'):
            self.codec.inspect(BytesIO(fixture([(name,b'Owned')])),CONFIG)
        self.assertEqual(len(self.codec._cache),2);self.assertLessEqual(self.codec._cache_bytes,32*1024**2)
        changed=bytearray(raw);start=fresh.state.index_offset;changed[start+4]^=1
        different=self.codec.inspect(BytesIO(changed),CONFIG)
        self.assertNotEqual(different.state.directory,fresh.state.directory)

    def test_header_footer_conflict_before_dependent_directory_read(self):
        raw=fixture();index=self.codec.inspect(BytesIO(raw),CONFIG);reads=[]
        class Source(BytesIO):
            def read(self,count=-1):reads.append((self.tell(),count));return super().read(count)
        changed=raw[:-1]+bytes([raw[-1]^1])
        with self.assertRaises(GameAssetError):self.codec.read_member(Source(changed),index,index.members[0].key,BytesIO(),CONFIG)
        self.assertEqual(reads,[(0,len(MAGIC)),(len(raw)-4,4)])

    def test_output_callback_cannot_redirect_extent_and_mutation_is_detected(self):
        raw=fixture();source=BytesIO(raw);index=self.codec.inspect(source,CONFIG);member=index.members[0];offset=member.state.offset
        class Output(BytesIO):
            def write(self,value):
                object.__setattr__(member.state,'offset',offset if value else index.members[1].state.offset)
                return super().write(value)
        out=Output();self.codec.read_member(source,index,member.key,out,CONFIG);self.assertEqual(out.getvalue(),b'Owned first')
        source=BytesIO(raw);fresh=self.codec.inspect(source,CONFIG)
        class ChangingOutput(BytesIO):
            def write(self,value):
                position=source.tell();source.seek(0);source.write(b'X');source.seek(position);return super().write(value)
        with self.assertRaises(GameAssetError):self.codec.rebuild(source,fresh,{},ChangingOutput(),CONFIG)

    def test_replacement_change_alias_and_cancellation_refusals(self):
        raw=fixture();source=BytesIO(raw);index=self.codec.inspect(source,CONFIG)
        with self.assertRaises(GameAssetError):self.codec.rebuild(source,index,{index.members[0].key:source},BytesIO(),CONFIG)
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'owned.nkpack';path.write_bytes(raw)
            with path.open('rb') as native,path.open('rb') as replacement:
                fresh=self.codec.inspect(native,CONFIG)
                with self.assertRaises(GameAssetError) as raised:self.codec.rebuild(native,fresh,{fresh.members[0].key:replacement},BytesIO(),CONFIG)
                self.assertEqual(raised.exception.code,'stream')
            self.assertEqual(path.read_bytes(),raw)
        replacement=BytesIO(b'Owned changed')
        class Output(BytesIO):
            def write(self,value):replacement.seek(0);replacement.write(b'Other');return super().write(value)
        with self.assertRaises(GameAssetError):self.codec.rebuild(source,index,{index.members[0].key:replacement},Output(),CONFIG)
        self.codec.cancellation=Cancellation(lambda:True)
        with self.assertRaises(PluginError):self.codec.inspect(source,CONFIG)

    def test_owned_public_host_graphics_import_noop_edit_export(self):
        from plugins.vn_nknoevl.plugin import setup
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets.workspace import create_workspace,export_workspace
        context=PluginContext('vn_nknoevl');setup(context)
        assets,formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():assets.register_image_codec(codec)
        png=encode_rgba_png(2,1,b'\x01\x02\x03\xff'*2);raw=fixture([('Images\\owned.png',png),('opaque.bin',b'Owned opaque')])
        ref=lambda codec,config:{'codec_id':codec,'version':'1.0.0','config':config}
        profile=profile_from_dict({'profile_id':'profile_lucy_graphics:owned','version':'1.0.0','name':'Owned NK fixture','engine':'Owned','edition':'Synthetic',
            'sources':[{'name':'owned.nkpack','sha256':sha256(raw).hexdigest(),'archive':ref(self.codec.codec_id,CONFIG),
                'rules':[{'pattern':'Images/*.png','kind':'image','codec':ref('vn_nknoevl:raster',{'format':'png'})},{'pattern':'*','kind':'passthrough','codec':None}]}]})
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);workspace=create_workspace({'owned.nkpack':BytesIO(raw)},profile,root/'workspace',assets,formats,context=NativePackageContext('en','pl'),reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']),1)
            output=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0);self.assertEqual((output.root/'owned.nkpack').read_bytes(),raw)
            image=workspace.manifest['assets'][0];changed=encode_rgba_png(2,1,b'\xff\x02\x03\xff'+b'\x01\x02\x03\xff')
            output=export_workspace(workspace.root,root/'edited',assets,formats,image_replacements={image['frames'][0]['image_path']:changed},reserve_bytes=0)
            result=(output.root/'owned.nkpack').read_bytes();self.assertEqual(result[:len(raw)],raw)
            source=BytesIO(result);index=self.codec.inspect(source,CONFIG)
            data=BytesIO();self.codec.read_member(source,index,index.members[0].key,data,CONFIG);self.assertEqual(decode_png_rgba(data.getvalue()),decode_png_rgba(changed))

    def test_real_profile_is_inert_pinned_and_graphics_only(self):
        from plugin_manifest import validate_manifest
        from scriptneko.game_assets.profile_bundle import read_profile_bundle
        from scriptneko.game_assets.catalog import read_profile_catalog
        root=plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_lucy_graphics')
        manifest=json.loads((root/'plugin.json').read_text());validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default']);self.assertNotIn('entrypoint',manifest)
        self.assertEqual(manifest['capabilities'],['game_profiles'])
        profiles=read_profile_bundle(root,manifest);self.assertEqual(len(profiles),1)
        self.assertEqual(set(read_profile_catalog({'path':root,'manifest':manifest})),{profiles[0].profile_id})
        self.assertEqual({s.name for s in profiles[0].sources},{'Images.nkpack','Particles.nkpack'})
        for source in profiles[0].sources:
            self.assertEqual(dict(source.archive.config),CONFIG);self.assertRegex(source.sha256,r'^[a-f0-9]{64}$')
            self.assertEqual({r.kind for r in source.rules},{'image','passthrough'})
            self.assertEqual({r.pattern for r in source.rules if r.kind=='image'},{'*.png','*.jpg'})
            self.assertTrue(all(r.codec is None or r.codec.codec_id=='vn_nknoevl:raster' for r in source.rules))

if __name__=='__main__':unittest.main()
