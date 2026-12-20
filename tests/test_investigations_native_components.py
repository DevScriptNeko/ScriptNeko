# SPDX-License-Identifier: GPL-3.0-only
"""Owned actual-format image→SerializedFile→UnityFS→catalogue CRC closure."""
from io import BytesIO
from unittest import TestCase
from plugins.vn_unity_container.investigations_storage import InvestigationsStorage
from plugins.vn_unity_container.investigations_rgba_image import InvestigationsLosslessImage,UNITY,VARIANT
from plugins.vn_unity_container.investigations_catalog import Catalog
from plugins.vn_unity_container.extended_bundle import VARIANT as BUNDLE
from plugins.vn_unity_container.serialized import SerializedArchiveCodec,VARIANT as SERIALIZED
from plugins.vn_unity_container.bundle_textures import RangeReader,NodeStream
from plugins.vn_unity_container.bc7 import two_color_block
from scriptneko.sdk import GameAssetError,encode_rgba_png,decode_png_rgba
from tests.test_rewrite_unityfs import fixture as bundle
from tests.test_rewrite_unity_serialized import fixture as serialized,texture
from tests.test_investigations_catalog import fixture as catalog_fixture


class InvestigationsNativeComponents(TestCase):
    def test_rgba_growth_keeps_native_crc_enabled_and_unrelated_nodes_exact(self):
        codec=InvestigationsStorage();cfg={'variant':BUNDLE};image=InvestigationsLosslessImage();image_cfg={'variant':VARIANT,'unity_version':UNITY}
        pixels=two_color_block(bytes((0,0,0,255))*16)
        body=texture(native_format=25,width=4,height=4,pixels=pixels,unity_version=UNITY)+bytes(16)
        cab,_,_=serialized([(9,28,body),(7,1,b'Owned opaque object')],version=22,unity_version=UNITY)
        source=bundle([('CAB-owned',cab),('CAB-owned.resS',b'Owned resource'),('opaque',b'Untouched node')],
            format_version=8,engine=UNITY,metadata_method=3,block_method=3,extra_flags=0x200,node_flags={0:4,1:0,2:0})
        original=BytesIO(source);index=codec.inspect(original,cfg);nodes=codec.nodes(index)
        crc=codec.virtual_crc32(original,index,cfg);self.assertNotEqual(crc,0)
        baseline_catalog=Catalog(Catalog(catalog_fixture()).update({'owned-a.bundle':(crc,len(source))}))
        doc=image.decode(body,image_cfg);frame=doc.frames[0];target=bytes((211,37,113,157))*16
        promoted=image.encode(doc,{frame.frame_id:encode_rgba_png(4,4,target)},image_cfg)
        native=SerializedArchiveCodec();s_cfg={'variant':SERIALIZED,'unity_version':UNITY};s_index=native.inspect(BytesIO(cab),s_cfg)
        changed_cab=BytesIO();key=next(m.key for m in s_index.members if m.state.class_id==28)
        native.rebuild(BytesIO(cab),s_index,{key:BytesIO(promoted)},changed_cab,s_cfg)
        changed=BytesIO();codec.rebuild(original,index,{nodes[0].key:BytesIO(changed_cab.getvalue())},changed,cfg)
        after=codec.inspect(BytesIO(changed.getvalue()),cfg);newcrc=codec.virtual_crc32(BytesIO(changed.getvalue()),after,cfg)
        updated=Catalog(baseline_catalog.update({'owned-a.bundle':(newcrc,len(changed.getvalue()))}))
        request=updated.targets(['owned-a.bundle'])['owned-a.bundle'];self.assertEqual(request.crc,newcrc);self.assertNotEqual(request.crc,0)
        self.assertEqual(request.size,len(changed.getvalue()));self.assertTrue(updated.extra.startswith(baseline_catalog.extra))
        reader=RangeReader(BytesIO(changed.getvalue()),codec,after)
        stream=NodeStream(reader,after.state.nodes[0]);fresh=native.inspect(stream,s_cfg)
        for member in fresh.members:
            output=BytesIO();native.read_member(stream,fresh,member.key,output,s_cfg)
            if member.state.class_id==28:self.assertEqual(decode_png_rgba(image.decode(output.getvalue(),image_cfg).frames[0].png)[2],target)
            else:self.assertEqual(output.getvalue(),b'Owned opaque object')
        for node,expected in zip(after.state.nodes[1:],(b'Owned resource',b'Untouched node'),strict=True):
            self.assertEqual(reader.read(node.offset,node.size),expected)
        self.assertEqual(original.getvalue(),source)

    def test_other_player_and_unqualified_opaque_hash_are_refused(self):
        for version,extra,digest in ((7,0,bytes(16)),(8,0x200,b'X'*16)):
            raw=bundle(format_version=version,engine=UNITY,extra_flags=extra,digest=digest)
            with self.assertRaises(GameAssetError):InvestigationsStorage().inspect(BytesIO(raw),{'variant':BUNDLE})
