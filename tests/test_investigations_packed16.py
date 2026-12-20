# SPDX-License-Identifier: GPL-3.0-only
from struct import pack
from unittest import TestCase
from plugins.vn_unity_container.investigations_packed16 import rgba_packed16,describe_packed16,InvestigationsPacked16Image,VARIANT
from plugins.vn_unity_container.investigations_rgba_image import UNITY
from scriptneko.sdk import decode_png_rgba,encode_rgba_png,GameAssetError
from tests.test_rewrite_unity_serialized import texture
from tests.test_rewrite_unity_serialized import fixture as serialized
from tests.test_rewrite_unityfs import fixture as bundle
from plugins.vn_unity_container.investigations_packed16_storage import InvestigationsExtendedBundle
from io import BytesIO


class InvestigationsPacked16(TestCase):
    def test_known_channel_masks_and_exhaustive_16_bit_expansion(self):
        self.assertEqual(rgba_packed16(bytes.fromhex('00f8e0071f00'),7),bytes.fromhex('ff0000ff00ff00ff0000ffff'))
        self.assertEqual(rgba_packed16(bytes.fromhex('3a5c'),2),bytes((204,51,170,85)))
        native=b''.join(pack('<H',v) for v in range(65536))
        for fmt in (2,7):
            rgba=rgba_packed16(native,fmt)
            for word in range(65536):
                r,g,b,a=rgba[word*4:word*4+4]
                reconstructed=((a//17)<<12)|((r//17)<<8)|((g//17)<<4)|(b//17) if fmt==2 else ((r>>3)<<11)|((g>>2)<<5)|(b>>3)
                self.assertEqual(reconstructed,word)

    def test_owned_native_noop_and_arbitrary_rgba_promotion(self):
        codec=InvestigationsPacked16Image();config={'variant':VARIANT,'unity_version':UNITY}
        for fmt in (2,7):
            raw=texture(width=4,height=4,native_format=fmt,pixels=b'\x3a\x5c'*16,unity_version=UNITY)
            layout=describe_packed16(raw[:73728],UNITY,len(raw));self.assertEqual(layout.native_format,fmt)
            doc=codec.decode(raw,config);self.assertEqual(codec.encode(doc,{},config),raw)
            pixels=bytes((211,37,113,157))*16
            changed=codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(4,4,pixels)},config)
            self.assertEqual(decode_png_rgba(codec.decode(changed,config).frames[0].png)[2],pixels)

    def test_wrong_version_and_format_fail_closed(self):
        raw=texture(width=4,height=4,native_format=7,pixels=b'\0'*32,unity_version=UNITY)
        with self.assertRaises(GameAssetError):describe_packed16(raw,'2020.3.30f1',len(raw))
        with self.assertRaises(GameAssetError):rgba_packed16(b'\0',7)

    def test_native_streamed_bundle_preserves_resource_prefix_and_promotes(self):
        codec=InvestigationsPacked16Image();config={'variant':VARIANT,'unity_version':UNITY}
        for fmt in (2,7):
            pixels=b'\x3a\x5c'*16
            native=texture(width=4,height=4,native_format=fmt,pixels=pixels,streamed=True,
                resource='archive:/CAB-owned/CAB-owned.resS',offset=0,unity_version=UNITY)
            cab,_,_=serialized([(9,28,native),(7,1,b'Owned opaque object')],version=22,unity_version=UNITY)
            original=bundle([('CAB-owned',cab),('CAB-owned.resS',pixels+b'Owned original prefix')],format_version=8,
                engine=UNITY,metadata_method=3,block_method=3,extra_flags=0x200,node_flags={0:4,1:0})
            leaf=InvestigationsExtendedBundle();cfg={'variant':leaf.variant};source=BytesIO(original);index=leaf.inspect(source,cfg)
            member,=index.members;projection=BytesIO();leaf.read_member(source,index,member.key,projection,cfg)
            doc=codec.decode(projection.getvalue(),config);wanted=bytes((211,37,113,157))*16
            edited=codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(4,4,wanted)},config)
            output=BytesIO();leaf.rebuild(source,index,{member.key:BytesIO(edited)},output,cfg)
            fresh=leaf.inspect(output,cfg);self.assertEqual([m.name for m in fresh.members],[member.name])
            result=BytesIO();leaf.read_member(output,fresh,fresh.members[0].key,result,cfg)
            self.assertEqual(decode_png_rgba(codec.decode(result.getvalue(),config).frames[0].png)[2],wanted)
