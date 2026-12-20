# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from contextlib import contextmanager
from hashlib import sha256
from dataclasses import replace
from random import Random
from struct import pack_into
from unittest import TestCase
from scriptneko.sdk import NativePackageContext,GameAssetError,decode_png_rgba,encode_rgba_png
from plugins.vn_bgi.cbg1 import _represent
from plugins.vn_bgi.cbg2_image import Cbg2PromotingImage,VARIANT as IMAGE
from plugins.vn_bgi.cbg_promotion_package import MakingCbgPromotionPackage,ARCHIVES,LOADER,VARIANT
from tests.test_bgi_cbg2_decode import fixture as image_fixture
from tests.test_rewrite_bgi_archive import fixture as archive_fixture

LOADER_BYTES=b'MZ'+bytes(126)
CFG={'variant':VARIANT};ICFG={'variant':IMAGE};CONTEXT=NativePackageContext('en','pl')


class OwnedPackage(MakingCbgPromotionPackage):
    loader_sha256=sha256(LOADER_BYTES).hexdigest()


def sources():
    return {ARCHIVES[0]:BytesIO(archive_fixture([('first',image_fixture()),('opaque.bin',b'Owned opaque bytes')])),
            ARCHIVES[1]:BytesIO(archive_fixture([('second',image_fixture(False))])),LOADER:BytesIO(LOADER_BYTES)}


class CbgPromotionTests(TestCase):
    def test_three_owned_lossless_pixel_promotions_and_equal_noops(self):
        codec=Cbg2PromotingImage()
        for seed in (0,1,0x12345678):
            raw=bytearray(image_fixture(seed!=1));pack_into('<I',raw,36,seed)
            metadata=bytes([1])*128+bytes([180,0,0,0]);raw[48:180]=_represent(metadata,seed,encode=True);raw=bytes(raw)
            doc=codec.decode(raw,ICFG);self.assertEqual(codec.encode(doc,{},ICFG),raw);self.assertEqual(codec.encode(doc,{'image':doc.frames[0].png},ICFG),raw)
            desired=Random(seed).randbytes(8*8*4)
            updated=codec.encode(doc,{'image':encode_rgba_png(8,8,desired)},ICFG)
            self.assertEqual(updated[46:48],b'\x01\0');self.assertEqual(updated[:32],raw[:32]);self.assertEqual(updated[36:40],raw[36:40])
            after=codec.decode(updated,ICFG);self.assertEqual(decode_png_rgba(after.frames[0].png)[2],desired)
            self.assertEqual(codec.encode(after,{},ICFG),updated)

    def test_exact_loader_is_required_before_any_archive_access(self):
        package=OwnedPackage();src=sources();src[LOADER]=BytesIO(b'MZ'+bytes([1])*126)
        with self.assertRaises(GameAssetError):package.inspect(src,CFG,context=CONTEXT)
        src=sources();del src[LOADER]
        with self.assertRaises(GameAssetError):package.inspect(src,CFG,context=CONTEXT)
        src=sources();src[ARCHIVES[1]]=src[ARCHIVES[0]]
        with self.assertRaises(GameAssetError):package.inspect(src,CFG,context=CONTEXT)

    def test_multi_archive_batch_order_and_opaque_passthrough(self):
        package=OwnedPackage();src=sources();index=package.inspect(src,CFG,context=CONTEXT);keys=tuple(m.key for m in reversed(index.members));seen=[];data={}
        @contextmanager
        def open_output(key):
            seen.append(key);out=BytesIO();yield out;data[key]=out.getvalue()
        package.read_members(src,index,keys,open_output,CFG,context=CONTEXT)
        self.assertEqual(tuple(seen),keys);self.assertIn(b'Owned opaque bytes',data.values())
        bad=replace(index,members=tuple(replace(m,state=None) for m in index.members))
        with self.assertRaises(GameAssetError):package.read_member(src,bad,keys[0],BytesIO(),CFG,context=CONTEXT)

    def test_native_archive_rebuild_preserves_loader_and_other_members(self):
        package=OwnedPackage();src=sources();original={k:v.getvalue() for k,v in src.items()};index=package.inspect(src,CFG,context=CONTEXT)
        empty={k:BytesIO() for k in src};package.rebuild(src,index,{},empty,CFG,context=CONTEXT)
        self.assertEqual({k:v.getvalue() for k,v in empty.items()},original)
        member=index.members[0];codec=Cbg2PromotingImage();doc=codec.decode(image_fixture(),ICFG);desired=Random(42).randbytes(256);target=codec.encode(doc,{'image':encode_rgba_png(8,8,desired)},ICFG)
        outputs={k:BytesIO() for k in src};package.rebuild(src,index,{member.key:BytesIO(target)},outputs,CFG,context=CONTEXT)
        self.assertEqual(outputs[LOADER].getvalue(),LOADER_BYTES);self.assertEqual(outputs[ARCHIVES[1]].getvalue(),original[ARCHIVES[1]])
        fresh=package.inspect(outputs,CFG,context=CONTEXT)
        for before,after in zip(index.members,fresh.members,strict=True):
            a,b=BytesIO(),BytesIO();package.read_member(src,index,before.key,a,CFG,context=CONTEXT);package.read_member(outputs,fresh,after.key,b,CFG,context=CONTEXT)
            if before.key==member.key:self.assertEqual(decode_png_rgba(codec.decode(b.getvalue(),ICFG).frames[0].png)[2],desired)
            else:self.assertEqual(a.getvalue(),b.getvalue())

    def test_changed_cbg2_or_forged_snapshot_rejected_before_write(self):
        package=OwnedPackage();src=sources();index=package.inspect(src,CFG,context=CONTEXT);target=bytearray(image_fixture());target[-1]^=1;outputs={k:BytesIO() for k in src}
        with self.assertRaises(GameAssetError):package.rebuild(src,index,{index.members[0].key:BytesIO(bytes(target))},outputs,CFG,context=CONTEXT)
        self.assertTrue(all(not v.getvalue() for v in outputs.values()))
        codec=Cbg2PromotingImage();doc=codec.decode(image_fixture(),ICFG)
        with self.assertRaises(GameAssetError):codec.encode(replace(doc,state=None),{},ICFG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{'image':encode_rgba_png(1,1,bytes(4))},ICFG)

    def test_image_mapping_callback_cannot_mutate_snapshot(self):
        codec=Cbg2PromotingImage();doc=codec.decode(image_fixture(),ICFG)
        class Evil(dict):
            def items(self):object.__setattr__(doc,'state',None);return super().items()
        with self.assertRaises(GameAssetError):codec.encode(doc,Evil(),ICFG)
