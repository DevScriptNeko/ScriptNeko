# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from io import BytesIO
from random import Random
from struct import pack,pack_into
from unittest import TestCase
from scriptneko.sdk import GameAssetError,NativePackageContext,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.rgba_promotion_package import RgbaPhysicalPackage
from plugins.vn_unity_container.somnium2_rgba_image import Somnium2LosslessRgbaImage,VARIANT
from plugins.vn_unity_container.somnium2_complete import Somnium2CompleteLayout
from plugins.vn_unity_container.somnium2_assets import UNITY
from plugins.vn_unity_container.texture_package import VARIANT as PACKAGE
from tests.test_rewrite_unity_serialized import fixture as serialized,text
from tests.test_somnium2_rgba_image import fixture

CFG={'variant':PACKAGE,'unity_version':UNITY,'asset_file':'owned.assets','resource_files':['pixels.resS']}
IMAGE={'variant':VARIANT,'unity_version':UNITY}
CONTEXT=NativePackageContext('ja','en')


def setup():
    objects=[];resource=bytearray(b'opaque resource prefix')
    for identity,fmt in enumerate((10,12,25),1):
        inline=fixture(fmt);layout=Somnium2CompleteLayout.describe_texture(inline,UNITY,len(inline));offset=len(resource)
        prefix=bytearray(inline[:layout.pixel_offset]);pack_into('<i',prefix,layout.pixel_offset-4,0)
        objects.append((identity,28,bytes(prefix)+pack('<QI',offset,layout.byte_count)+text('pixels.resS')));resource.extend(inline[layout.pixel_offset:]);resource.extend(b'opaque-gap')
    objects.append((4,28,fixture(12,tail=bytes(16))));objects.append((5,49,b'opaque object'))
    raw,records,start=serialized(objects,version=22,unity_version=UNITY)
    return {'owned.assets':BytesIO(raw),'pixels.resS':BytesIO(bytes(resource))},start


class RgbaPhysicalTests(TestCase):
    def test_all_streamed_and_inline_bc_families_promote_with_original_prefix_retained(self):
        sources,start=setup();writer=RgbaPhysicalPackage();image=Somnium2LosslessRgbaImage();index=writer.inspect(sources,CFG,context=CONTEXT);self.assertEqual(len(index.members),4)
        replacements={};desired={}
        for i,member in enumerate(index.members):
            carrier=BytesIO();writer.read_member(sources,index,member.key,carrier,CFG,context=CONTEXT);doc=image.decode(carrier.getvalue(),IMAGE);frame=doc.frames[0];pixels=Random(i).randbytes(frame.width*frame.height*4);desired[member.key]=(doc,pixels)
            replacements[member.key]=BytesIO(image.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},IMAGE))
        outputs={n:BytesIO() for n in sources};writer.rebuild(sources,index,replacements,outputs,CFG,context=CONTEXT)
        self.assertTrue(outputs['pixels.resS'].getvalue().startswith(sources['pixels.resS'].getvalue()));self.assertEqual(outputs['owned.assets'].getvalue()[start:start+len(sources['owned.assets'].getvalue())-start],sources['owned.assets'].getvalue()[start:])
        fresh=writer.inspect(outputs,CFG,context=CONTEXT);self.assertEqual([(m.key,m.name) for m in index.members],[(m.key,m.name) for m in fresh.members])
        for member in fresh.members:
            carrier=BytesIO();writer.read_member(outputs,fresh,member.key,carrier,CFG,context=CONTEXT);doc=image.decode(carrier.getvalue(),IMAGE);before,pixels=desired[member.key];self.assertEqual(decode_png_rgba(doc.frames[0].png)[2],pixels)
            self.assertEqual(member.state.layout.native_format,4)
            for old,new in zip(before.frames[1:],doc.frames[1:],strict=True):self.assertEqual(decode_png_rgba(old.png),decode_png_rgba(new.png))

    def test_empty_and_equal_replacements_are_native_byte_exact(self):
        sources,_=setup();writer=RgbaPhysicalPackage();index=writer.inspect(sources,CFG,context=CONTEXT)
        replacements={}
        for member in index.members:
            raw=BytesIO();writer.read_member(sources,index,member.key,raw,CFG,context=CONTEXT);replacements[member.key]=raw
        for changes in ({},replacements):
            outputs={n:BytesIO() for n in sources};writer.rebuild(sources,index,changes,outputs,CFG,context=CONTEXT);self.assertEqual({n:o.getvalue() for n,o in outputs.items()},{n:s.getvalue() for n,s in sources.items()})

    def test_unreviewed_field_changes_and_snapshot_mutations_are_rejected(self):
        sources,_=setup();writer=RgbaPhysicalPackage();index=writer.inspect(sources,CFG,context=CONTEXT);member=index.members[0];raw=BytesIO();writer.read_member(sources,index,member.key,raw,CFG,context=CONTEXT);bad=bytearray(raw.getvalue());bad[8]^=1
        with self.assertRaises(GameAssetError):writer.rebuild(sources,index,{member.key:BytesIO(bad)},{n:BytesIO() for n in sources},CFG,context=CONTEXT)
        forged=replace(index,state=replace(index.state,files=()))
        with self.assertRaises(GameAssetError):writer.rebuild(sources,forged,{}, {n:BytesIO() for n in sources},CFG,context=CONTEXT)
        with self.assertRaises(GameAssetError):writer.rebuild(sources,index,{},sources,CFG,context=CONTEXT)
