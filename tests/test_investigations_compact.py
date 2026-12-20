# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from struct import pack
from unittest import TestCase
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
import zlib,json
import random
from unittest.mock import patch
from plugins.vn_unity_container.investigations_compact import (
    compress,decompress,MAGIC,CompactSnapshot,InvestigationsCompactImage,InvestigationsCompactGraphics,VARIANT,IMAGE_VARIANT)
from plugins.vn_unity_container.investigations_graphics_package import CATALOG,SETTINGS,PLAYER
from plugins.vn_unity_container.investigations_rgba_image import UNITY
from scriptneko.sdk import ArchiveIndex,GameAssetError,NativePackageContext,profile_from_dict,encode_rgba_png,decode_png_rgba
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from tests import test_investigations_graphics_package as fixtures
from tests.test_rewrite_unity_serialized import texture
from plugins.vn_unity_container.proof_facts import capture,Oversize
from tests.test_rewrite_unity_serialized import fixture as serialized
from tests.test_rewrite_unityfs import fixture as bundle
from plugins.vn_unity_container.investigations_catalog import Catalog
NAME=fixtures.NAME


class CompactCarrier(TestCase):
    def test_normal_sdk_import_carrier_larger_than_eight_mib_uses_bounded_writes(self):
        owned=fixtures.InvestigationsWholeGraphics();owned.setUp()
        width=height=1536;pixels=random.Random(17).randbytes(width*height*4)
        body=texture(width=width,height=height,native_format=4,pixels=pixels,streamed=True,
            offset=0,resource='archive:/CAB-owned/CAB-owned.resS',unity_version=UNITY)
        cab,_,_=serialized([(9,28,body)],version=22,unity_version=UNITY)
        raw=bundle([('CAB-owned',cab),('CAB-owned.resS',pixels)],format_version=8,engine=UNITY,
            metadata_method=3,block_method=3,extra_flags=0x200,node_flags={0:4,1:0},chunk_size=65536)
        owned.originals[NAME]=raw
        index=owned.leaf.inspect(BytesIO(raw),{'variant':owned.leaf.variant})
        crc=owned.leaf.bundle.virtual_crc32(BytesIO(raw),index.state.bundle_index)
        owned.originals[CATALOG]=Catalog(owned.originals[CATALOG]).update({'owned-a.bundle':(crc,len(raw))})
        scope={'groups':list(owned.codec.groups),'readonly':dict(owned.codec.readonly)}
        class Package(InvestigationsCompactGraphics):
            expected_groups=1;expected_files=4
            @classmethod
            def load_scope(cls):return scope
        codec=Package();image=InvestigationsCompactImage();assets=GameAssetRegistry();formats=FormatRegistry()
        assets.register_package_codec(codec);assets.register_image_codec(image)
        profile=profile_from_dict({'profile_id':'owned_compact:large','version':'1.0.0','name':'Owned large compact image',
            'engine':'Owned Unity2022 fixture','edition':'Owned fixture','sources':[{'name':NAME,
            'package':{'codec_id':codec.codec_id,'version':'1.0.0','config':{'variant':VARIANT}},
            'files':[{'name':n,'sha256':sha256(b).hexdigest()} for n,b in owned.originals.items()],
            'rules':[{'pattern':'*','kind':'image','codec':{'codec_id':image.codec_id,'version':'1.0.0',
            'config':{'variant':IMAGE_VARIANT,'unity_version':UNITY}}}]}]})
        with TemporaryDirectory() as temporary:
            work=create_workspace(owned.streams(),profile,Path(temporary)/'work',assets,formats,
                context=NativePackageContext('en','pl'),import_kinds=['image'],reserve_bytes=0)
            asset,=work.manifest['assets'];self.assertGreater(asset['native_size'],8*1024**2)
            frame,=asset['frames'];actual=decode_png_rgba((work.root/frame['image_path']).read_bytes())[2]
            pitch=width*4;expected=b''.join(pixels[start:start+pitch] for start in reversed(range(0,len(pixels),pitch)))
            self.assertEqual(actual,expected)

    def test_unity_bottom_up_rows_are_upright_png_and_edits_invert_once(self):
        blue=bytes((0,0,255,255));green=bytes((0,255,0,255));red=bytes((255,0,0,255));white=b'\xff'*4
        raw=compress(texture(width=2,height=2,native_format=4,pixels=blue+green+red+white,unity_version=UNITY))
        image=InvestigationsCompactImage();config={'variant':IMAGE_VARIANT,'unity_version':UNITY};doc=image.decode(raw,config)
        self.assertEqual(decode_png_rgba(doc.frames[0].png)[2],red+white+blue+green)
        wanted=bytes((211,37,113,157))+white+blue+green
        edited=image.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,2,wanted)},config)
        self.assertEqual(decode_png_rgba(image.decode(edited,config).frames[0].png)[2],wanted)

    def test_packed16_image_noop_and_arbitrary_rgba_edit(self):
        image=InvestigationsCompactImage();config={'variant':IMAGE_VARIANT,'unity_version':UNITY}
        for fmt in (2,7):
            raw=compress(texture(width=4,height=4,native_format=fmt,pixels=b'\x3a\x5c'*16,unity_version=UNITY))
            doc=image.decode(raw,config);self.assertEqual(image.encode(doc,{},config),raw)
            wanted=bytes((211,37,113,157))*16
            edited=image.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(4,4,wanted)},config)
            self.assertEqual(decode_png_rgba(image.decode(edited,config).frames[0].png)[2],wanted)

    def test_exact_native_lineage_and_bounded_bad_streams(self):
        native=b'Owned native bytes'*10000;carrier=compress(native)
        self.assertEqual(decompress(carrier),native)
        for bad in (carrier[:-1],carrier+b'junk',carrier[:16]+b'\0'*32+carrier[48:],
                    MAGIC+pack('<Q',1)+sha256(b'x').digest()+zlib.compress(b'x'*1000000),
                    MAGIC+pack('<Q',128*1024**2+1)+b'\0'*32+zlib.compress(b'x')):
            with self.assertRaises(GameAssetError):decompress(bad)

    def test_normal_sdk_complete_group_noop_change_and_fresh_native_readback(self):
        owned=fixtures.InvestigationsWholeGraphics();owned.setUp()
        scope={'groups':list(owned.codec.groups),'readonly':dict(owned.codec.readonly)}
        class Package(InvestigationsCompactGraphics):
            expected_groups=1;expected_files=4
            @classmethod
            def load_scope(cls):return scope
        codec=Package();image=InvestigationsCompactImage();assets=GameAssetRegistry();formats=FormatRegistry()
        assets.register_package_codec(codec);assets.register_image_codec(image)
        profile=profile_from_dict({'profile_id':'owned_compact:graphics','version':'1.0.0','name':'Owned compact graphics',
            'engine':'Owned Unity2022 fixture','edition':'Owned fixture','sources':[{'name':NAME,
            'package':{'codec_id':codec.codec_id,'version':'1.0.0','config':{'variant':VARIANT}},
            'files':[{'name':n,'sha256':sha256(b).hexdigest()} for n,b in owned.originals.items()],
            'rules':[{'pattern':'*','kind':'image','codec':{'codec_id':image.codec_id,'version':'1.0.0',
            'config':{'variant':IMAGE_VARIANT,'unity_version':UNITY}}}]}]})
        context=NativePackageContext('en','pl')
        with TemporaryDirectory() as temporary:
            root=Path(temporary);work=create_workspace(owned.streams(),profile,root/'work',assets,formats,context=context,import_kinds=['image'],reserve_bytes=0)
            noop=export_workspace(work.root,root/'noop',assets,formats,reserve_bytes=0)
            for name,body in owned.originals.items():self.assertEqual((noop.root/name).read_bytes(),body)
            asset,=work.manifest['assets'];frame,=asset['frames'];wanted=bytes((211,37,113,157))*16
            result=export_workspace(work.root,root/'edit',assets,formats,image_replacements={frame['image_path']:encode_rgba_png(4,4,wanted)},reserve_bytes=0)
            sources={name:BytesIO((result.root/name).read_bytes()) for name in owned.originals}
            fresh=codec.inspect(sources,{'variant':VARIANT},context=context);out=BytesIO()
            member=fresh.members[0];size=member.size;object.__setattr__(member,'size',size+1)
            with self.assertRaises(GameAssetError):codec.checked(sources,fresh,{'variant':VARIANT},context)
            object.__setattr__(member,'size',size)
            codec.read_member(sources,fresh,fresh.members[0].key,out,{'variant':VARIANT},context=context)
            doc=image.decode(out.getvalue(),{'variant':IMAGE_VARIANT,'unity_version':UNITY})
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2],wanted)
            for name in (SETTINGS,PLAYER):self.assertEqual((result.root/name).read_bytes(),owned.originals[name])
            root_only=ArchiveIndex(fresh.codec_id,fresh.members,CompactSnapshot((),fresh.state.readonly,fresh.state.locales,fresh.state.records))
            budget=max(len(capture(piece,codec._compact_schema)[0]) for piece in (root_only,*fresh.state.children))
            self.assertGreater(len(capture(fresh,codec._compact_schema)[0]),budget)
            with patch('plugins.vn_unity_container.proof_facts.MAX_PROOF',budget):
                with self.assertRaises(Oversize):capture(fresh,codec._compact_schema)
                fingerprint,private=codec.proof(fresh)
                self.assertEqual(fingerprint,codec._compact_cache[1])
                self.assertEqual(len(private.state.children),1)
            # Cached descriptor facts are never a substitute for the bytes
            # actually submitted by a native projection.
            witness,cached=codec._compact_records[0];record=cached[0]
            codec._compact_records[0]=(witness,(record[:4]+(b'\0'*32,),))
            corrupted=codec.inspect(sources,{'variant':VARIANT},context=context);rejected=BytesIO()
            with self.assertRaises(GameAssetError):
                codec.read_member(sources,corrupted,corrupted.members[0].key,rejected,{'variant':VARIANT},context=context)
            self.assertEqual(rejected.getvalue(),b'')
