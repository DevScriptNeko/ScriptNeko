"""Owned native resource above legacy cap; no global limit change."""
from io import BytesIO
from tempfile import TemporaryFile
import pytest

from tests.test_rewrite_unity_serialized import fixture, texture
from plugins.vn_unity_container.unbound_complete_graphics import UnboundCompleteGraphics
from plugins.vn_unity_container.unbound_plus_package import MultiPlus
from plugins.vn_unity_container.texture_package import VARIANT
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE
from scriptneko.sdk import NativePackageContext, GameAssetError, encode_rgba_png, decode_png_rgba


def test_large_appended_sidecar_native_edit_fresh_and_legacy_refusal(tmp_path):
    config={'variant':VARIANT,'unity_version':'2020.3.31f1','asset_file':'owned.assets',
            'resource_files':['owned.resS']}
    context=NativePackageContext('en','pl')
    pixel=bytes(range(16))
    body=texture(streamed=True,resource='owned.resS',offset=3,unity_version='2020.3.31f1',pixels=pixel)
    asset,_,_=fixture([(1,28,body),(2,1,b'opaque')],version=22,unity_version='2020.3.31f1')
    with TemporaryFile(dir=tmp_path)as resource, TemporaryFile(dir=tmp_path)as changed_resource:
        resource.write(b'GAP'+pixel)
        resource.truncate(257*1024**2)
        sources={'owned.assets':BytesIO(asset),'owned.resS':resource}
        with pytest.raises(GameAssetError)as failure:
            MultiPlus().inspect(sources,config,context=context)
        assert failure.value.code=='limit'
        codec=UnboundCompleteGraphics()
        index=codec.inspect(sources,config,context=context)
        member,=index.members
        projected=BytesIO();codec.read_member(sources,index,member.key,projected,config,context=context)
        image=RawTextureCodec();ic={'variant':IMAGE,'unity_version':'2020.3.31f1'}
        doc=image.decode(projected.getvalue(),ic)
        target=bytes([pixel[0]^0x55])+pixel[1:]
        changed=image.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,2,target)},ic)
        outputs={'owned.assets':BytesIO(),'owned.resS':changed_resource}
        codec.rebuild(sources,index,{member.key:BytesIO(changed)},outputs,config,context=context)
        changed_resource.seek(0,2)
        assert changed_resource.tell()==257*1024**2+16
        resource.seek(0);changed_resource.seek(0)
        remaining=257*1024**2
        while remaining:
            a=resource.read(min(1024**2,remaining));b=changed_resource.read(len(a));assert a==b
            remaining-=len(a)
        fresh=codec.inspect(outputs,config,context=context)
        sink=BytesIO();codec.read_member(outputs,fresh,member.key,sink,config,context=context)
        assert decode_png_rgba(image.decode(sink.getvalue(),ic).frames[0].png)[2]==target
