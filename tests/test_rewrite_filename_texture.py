# SPDX-License-Identifier: GPL-3.0-only
"""Owned Texture fixtures; no external implementation or game resources."""
from dataclasses import replace
from pathlib import Path
from io import BytesIO
from hashlib import sha256
import struct,tempfile,unittest,zlib
from unittest.mock import patch
from collections.abc import Mapping
from plugins.vn_filename_texture.texture import TextureImageCodec,CONFIG
from scriptneko.sdk import ImageFrame,Cancellation,GameAssetError,PluginError,PluginContext,NativePackageContext,profile_from_dict,decode_png_rgba,encode_rgba_png

def literal(data):return b'LZ77'+struct.pack('<III',len(data),0x12345678,16+(len(data)+7)//8)+bytes((len(data)+7)//8)+data
def fixture(width=2,height=1,pixels=None,compression=False,wrapped=False,payload=None,alignment=16):
    pixels=pixels if pixels is not None else b'\x01\x02\x03\xff'*(width*height)
    payload=payload if payload is not None else literal(pixels) if compression else pixels
    header=b'Texture'+b' '*13+struct.pack('<IIIIHH',40+len(payload),0x4000,0x08100000,len(payload),width,height)
    body=header+payload;body+=bytes((-len(body))%8)
    parts=b'Parts'+b' '*15+struct.pack('<II8f',60,1,1.0,2.0,3.0,4.0,0.0,0.0,1.0,1.0)
    body+=parts;body+=bytes((-len(body))%8);body+=b'Anime'+b' '*15+struct.pack('<II',28,0);body+=bytes((-len(body))%alignment)
    if wrapped:
        packed=zlib.compress(body,9);return b'ZLIB'+struct.pack('<II',len(body),len(packed))+packed
    return body

class TextureTests(unittest.TestCase):
    def setUp(self):self.codec=TextureImageCodec()

    def test_native_bgra_oracle_and_all_empty_equal_noops(self):
        for compression in (False,True):
            for wrapped in (False,True):
                raw=fixture(compression=compression,wrapped=wrapped);image=self.codec.decode(raw,CONFIG)
                self.assertEqual(decode_png_rgba(image.frames[0].png),(2,1,b'\x03\x02\x01\xff'*2))
                self.assertEqual(self.codec.encode(image,{},CONFIG),raw)
                self.assertEqual(self.codec.encode(image,{'sheet':image.frames[0].png},CONFIG),raw)

    def test_lz77_overlapping_reference_and_separate_control_region(self):
        raw=fixture(4,1,payload=b'LZ77'+struct.pack('<III',16,98765,17)+b'\x40\x00\x01\x0c')
        image=self.codec.decode(raw,CONFIG);self.assertEqual(image.state.rgba,bytes(16))

    def test_eight_byte_final_alignment_noop_and_pixel_rebuild(self):
        raw=fixture(width=3,alignment=8);self.assertEqual(len(raw)%16,8)
        image=self.codec.decode(raw,CONFIG);self.assertEqual(self.codec.encode(image,{},CONFIG),raw)
        changed=bytes([image.state.rgba[0]^1])+image.state.rgba[1:]
        output=self.codec.encode(image,{'sheet':encode_rgba_png(3,1,changed)},CONFIG);updated=self.codec.decode(output,CONFIG)
        self.assertEqual(updated.state.rgba,changed);self.assertEqual(updated.state.metadata,image.state.metadata)

    def test_native_pixel_writer_keeps_geometry_mode_and_exact_parts_bytes(self):
        for wrapped in (False,True):
            raw=fixture(compression=True,wrapped=wrapped);image=self.codec.decode(raw,CONFIG)
            pixels=bytes([image.state.rgba[0]^1])+image.state.rgba[1:]
            output=self.codec.encode(image,{'sheet':encode_rgba_png(2,1,pixels)},CONFIG);updated=self.codec.decode(output,CONFIG)
            self.assertEqual(updated.state.rgba,pixels);self.assertEqual(updated.state.metadata,image.state.metadata)
            self.assertEqual(updated.state.header[:20],image.state.header[:20]);self.assertEqual(updated.state.header[24:32],image.state.header[24:32]);self.assertEqual(updated.state.header[36:],image.state.header[36:])
            self.assertEqual(updated.state.wrapped,wrapped)

    def test_dimensions_formats_metadata_alignment_and_trailing_refusals(self):
        raw=fixture();cases=[b'',raw[:39],raw+b'X',b'X'+raw[1:],raw[:24]+struct.pack('<I',1)+raw[28:],raw[:28]+bytes(4)+raw[32:],
            raw[:36]+struct.pack('<H',0)+raw[38:],raw[:36]+struct.pack('<H',8193)+raw[38:],raw[:20]+struct.pack('<I',999999)+raw[24:],
            raw.replace(b'Parts',b'Other'),raw.replace(b'Anime',b'Other')]
        corrupted=bytearray(raw);corrupted[-1]=1;cases.append(bytes(corrupted))
        for data in cases:
            with self.subTest(header=data[:40]),self.assertRaises(GameAssetError):self.codec.decode(data,CONFIG)
        with self.assertRaises(GameAssetError):self.codec.decode(raw,{})

    def test_lz77_malformed_flags_offsets_backreferences_counts_and_trailing(self):
        valid=literal(b'abcdefgh');cases=[valid[:15],valid+b'X',valid[:12]+struct.pack('<I',16)+valid[16:],
            b'LZ77'+struct.pack('<III',8,1,17)+b'\x80\x00\x05',b'LZ77'+struct.pack('<III',8,1,17)+b'\x80\x01\x05',
            valid[:4]+struct.pack('<I',7)+valid[8:],literal(b'abc')[:16]+b'\x01abc']
        for data in cases:
            with self.subTest(data=data),self.assertRaises(GameAssetError):self.codec.lz77(data,8)
        import plugins.vn_filename_texture.texture as module
        with patch.object(module,'MAX_OPERATIONS',1),self.assertRaises(GameAssetError):self.codec.lz77(valid,8)

    def test_zlib_checksum_exact_counts_and_trailing_refusals(self):
        raw=fixture(wrapped=True);cases=[raw[:-1],raw+b'X',raw[:4]+struct.pack('<I',99999)+raw[8:],raw[:8]+bytes(4)+raw[12:]]
        corrupted=bytearray(raw);corrupted[-1]^=1;cases.append(bytes(corrupted))
        for data in cases:
            with self.subTest(header=data[:16]),self.assertRaises(GameAssetError):self.codec.decode(data,CONFIG)

    def test_snapshots_frame_views_geometry_and_nonrepresentable_magic(self):
        raw=fixture();image=self.codec.decode(raw,CONFIG)
        for forged in (replace(image,state=None),replace(image,state=replace(image.state,width=2.0)),
                       replace(image,state=replace(image.state,wrapped=0)),replace(image,frames=(replace(image.frames[0],state={}),))):
            with self.assertRaises(GameAssetError):self.codec.encode(forged,{},CONFIG)
        for replacements in ({'unknown':image.frames[0].png},{'sheet':encode_rgba_png(1,1,bytes(4))},
                             {'sheet':encode_rgba_png(2,1,b'7ZL7'+bytes(4))}):
            with self.assertRaises(GameAssetError):self.codec.encode(image,replacements,CONFIG)

    def test_cache_alias_isolation_literal_mutations_limits_and_cancellation(self):
        raw=fixture(compression=True,wrapped=True);image=self.codec.decode(raw,CONFIG)
        object.__setattr__(image.state,'rgba',bytes(len(image.state.rgba)))
        with self.assertRaises(GameAssetError):self.codec.encode(image,{},CONFIG)
        fresh=self.codec.decode(raw,CONFIG);self.assertNotEqual(fresh.state.rgba,image.state.rgba);self.assertIsNot(fresh.state,image.state)
        for mutation in (raw+b'X',raw[:-1]+bytes([raw[-1]^1]),fixture(width=0)):
            with self.assertRaises(GameAssetError):self.codec.decode(mutation,CONFIG)
        for value in (b'abcdefgh',b'ijklmnop',b'qrstuvwx'):self.codec.decode(fixture(pixels=value),CONFIG)
        self.assertEqual(len(self.codec._cache),2);self.assertLessEqual(self.codec._cache_bytes,64*1024**2)
        import plugins.vn_filename_texture.texture as module
        with patch.object(module,'MAX_CACHE_BYTES',1):
            uncached=TextureImageCodec();uncached.decode(raw,CONFIG);self.assertFalse(uncached._cache)
        self.codec.cancellation=Cancellation(lambda:True)
        with self.assertRaises(PluginError):self.codec.decode(raw,CONFIG)

    def test_empty_mapping_callback_cannot_replace_original_native_bytes(self):
        raw=fixture(compression=True);image=self.codec.decode(raw,CONFIG)
        class MutatingEmpty(Mapping):
            def __iter__(self):
                object.__setattr__(image,'raw',b'Forged native bytes')
                object.__setattr__(image.state,'header',b'Forged header')
                object.__setattr__(image.state,'metadata',b'Forged metadata')
                return iter(())
            def __len__(self):return 0
            def __getitem__(self,key):raise KeyError(key)
        self.assertEqual(self.codec.encode(image,MutatingEmpty(),CONFIG),raw)

    def test_changed_mapping_callback_cannot_mutate_canonical_writer_facts(self):
        raw=fixture(compression=True,wrapped=True);image=self.codec.decode(raw,CONFIG)
        original_metadata=image.state.metadata;pixels=bytes([image.state.rgba[0]^1])+image.state.rgba[1:]
        png=encode_rgba_png(2,1,pixels)
        class MutatingChanged(Mapping):
            def __iter__(self):
                object.__setattr__(image,'raw',b'Forged native bytes')
                object.__setattr__(image.state,'header',b'Forged header')
                object.__setattr__(image.state,'metadata',b'Forged metadata')
                object.__setattr__(image.state,'width',9999)
                return iter(('sheet',))
            def __len__(self):return 1
            def __getitem__(self,key):
                if key!='sheet':raise KeyError(key)
                object.__setattr__(image.state,'rgba',bytes(len(pixels)))
                return png
        result=self.codec.encode(image,MutatingChanged(),CONFIG);updated=self.codec.decode(result,CONFIG)
        self.assertEqual(updated.state.rgba,pixels);self.assertEqual(updated.state.metadata,original_metadata)
        self.assertEqual((updated.state.width,updated.state.height),(2,1))

    def test_owned_actual_host_sheet_import_noop_pixel_edit_and_native_export(self):
        from plugins.vn_filename_texture.plugin import setup
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets.workspace import create_workspace,export_workspace
        context=PluginContext('vn_filename_texture');setup(context);assets,formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():assets.register_image_codec(codec)
        raw=fixture(compression=True,wrapped=True)
        profile=profile_from_dict({'profile_id':'profile_psychedelica:owned','version':'1.0.0','name':'Owned Texture fixture','engine':'Owned','edition':'Synthetic',
          'sources':[{'name':'owned.tex','sha256':sha256(raw).hexdigest(),'archive':{'codec_id':'vn_filename_texture:loose','version':'1.0.0','config':{'member_name':'owned.tex'}},
            'rules':[{'pattern':'owned.tex','kind':'image','codec':{'codec_id':self.codec.codec_id,'version':'1.0.0','config':CONFIG}}]}]})
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);workspace=create_workspace({'owned.tex':BytesIO(raw)},profile,root/'workspace',assets,formats,context=NativePackageContext('en','pl'),reserve_bytes=0)
            noop=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0);self.assertEqual((noop.root/'owned.tex').read_bytes(),raw)
            original=self.codec.decode(raw,CONFIG);pixels=bytes([original.state.rgba[0]^1])+original.state.rgba[1:];png=encode_rgba_png(2,1,pixels)
            frame=workspace.manifest['assets'][0]['frames'][0]
            output=export_workspace(workspace.root,root/'edited',assets,formats,image_replacements={frame['image_path']:png},reserve_bytes=0)
            updated=self.codec.decode((output.root/'owned.tex').read_bytes(),CONFIG)
            self.assertEqual(updated.state.rgba,pixels);self.assertEqual(updated.state.metadata,original.state.metadata)

if __name__=='__main__':unittest.main()
