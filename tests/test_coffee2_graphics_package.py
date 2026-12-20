# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from hashlib import sha256
from threading import RLock
from struct import pack
import json,base64
from unittest import TestCase
from scriptneko.sdk import NativePackageContext,GameAssetError,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.coffee2_graphics_package import Coffee2GraphicsPackage,VARIANT
from plugins.vn_unity_container.coffee2_rgba import Coffee2Bundle,Coffee2RgbaImage,UNITY
from plugins.vn_unity_container.coffee2_catalog import make_template,Coffee2Catalog
from plugins.vn_unity_container.investigations_catalog import ASSEMBLY,OPTIONS,PROVIDER,PREFIX
from tests.test_rewrite_unityfs import fixture as bundle
from tests.test_rewrite_unity_serialized import fixture as serialized,texture

A='Folder/owned-a.bundle';B='Other/owned-b.bundle';CAT='aa/catalog.json';CTX=NativePackageContext('en','pl');CFG={'variant':VARIANT}


def catalog(crc,size):
    def option(name,crc,size,hash_value):
        value={'m_Hash':hash_value,'m_Crc':crc,'m_Timeout':0,'m_ChunkedTransfer':False,'m_RedirectLimit':-1,'m_RetryCount':0,'m_BundleName':name,'m_AssetLoadMode':0,'m_BundleSize':size,'m_UseCrcForCachedBundles':False,'m_UseUWRForLocalBundles':False,'m_ClearOtherCachedVersionsWhenLoaded':False};raw=json.dumps(value).encode('utf-16le');return b'\x07'+bytes([len(ASSEMBLY)])+ASSEMBLY.encode()+bytes([len(OPTIONS)])+OPTIONS.encode()+pack('<i',len(raw))+raw
    first=option('owned-a',crc,size,'a'*32);extra=first+option('owned-b',0,17,'');entries=pack('<i',2)+pack('<7i',0,0,-1,0,0,0,0)+pack('<7i',1,0,-1,0,len(first),0,0)
    value={'m_InternalIdPrefixes':[],'m_InternalIds':[PREFIX+A,PREFIX+B],'m_ProviderIds':[PROVIDER],'m_ResourceProviderData':[{'m_Id':PROVIDER,'m_ObjectType':{'m_AssemblyName':ASSEMBLY,'m_ClassName':PROVIDER},'m_Data':''}],'m_resourceTypes':[{'m_AssemblyName':ASSEMBLY,'m_ClassName':'UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource'}],'m_EntryDataString':base64.b64encode(entries).decode(),'m_ExtraDataString':base64.b64encode(extra).decode(),'opaque':'owned immutable metadata'}
    return json.dumps(value,indent=2).encode()


class Owned(Coffee2GraphicsPackage):
    def __init__(self,template):
        self.cancellation=None;self.groups=tuple({'kind':'bundle','name':n,'files':[n]} for n in(A,B));self.readonly=(('owned.loader',sha256(b'owned loader').hexdigest()),);self.catalog_name=CAT;self.catalog_template=template;self.crc_bundle=A;self.expected_images=2;self.required=frozenset((A,B,CAT,'owned.loader'));self.children=(Coffee2Bundle(),Coffee2Bundle());self.crc_group=0;self._crc_proofs=set();self._crc_lock=RLock()


def setup():
    cab,_,_=serialized([(1,28,texture(unity_version=UNITY)+bytes(16)),(2,49,b'owned opaque body')],version=22,unity_version=UNITY);raw=bundle([('CAB-owned',cab),('opaque',b'owned opaque bytes')],format_version=8,engine=UNITY,metadata_method=3,block_method=3,extra_flags=0x200);leaf=Coffee2Bundle();stream=BytesIO(raw);index=leaf.bundle.inspect(stream);crc=leaf.bundle.virtual_crc32(stream,index);assert crc
    data=catalog(crc,len(raw));template=make_template(data,A);return Owned(template),{A:BytesIO(raw),B:BytesIO(raw),CAT:BytesIO(data),'owned.loader':BytesIO(b'owned loader')}


class Coffee2GraphicsTests(TestCase):
    def test_actual_crc_stays_enabled_and_updated_with_write_only_sdk_style_outputs(self):
        codec,sources=setup();index=codec.inspect(sources,CFG,context=CTX);member=index.members[0];raw=BytesIO();codec.read_member(sources,index,member.key,raw,CFG,context=CTX);image=Coffee2RgbaImage();doc=image.decode(raw.getvalue(),image.image_config());frame=doc.frames[0];w,h,p=decode_png_rgba(frame.png);target=bytes((23,79,137,193))+p[4:];updated=image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,target)},image.image_config())
        class WriteOnly:
            def __init__(self):self.inner=BytesIO()
            def write(self,value):return self.inner.write(value)
            def seek(self,*args):return self.inner.seek(*args)
            def tell(self):return self.inner.tell()
            def truncate(self,*args):return self.inner.truncate(*args)
        outputs={n:WriteOnly() for n in sources};codec.rebuild(sources,index,{member.key:BytesIO(updated)},outputs,CFG,context=CTX);built={n:BytesIO(o.inner.getvalue()) for n,o in outputs.items()};fresh=codec.inspect(built,CFG,context=CTX);actual=Coffee2Catalog(built[CAT].getvalue(),codec.catalog_template);native=codec.children[0].bundle.inspect(built[A]);self.assertEqual(actual.crc,codec.children[0].bundle.virtual_crc32(built[A],native));self.assertNotEqual(actual.crc,0);self.assertEqual(actual.size,len(built[A].getvalue()));self.assertTrue(actual.wire.extra.startswith(Coffee2Catalog(sources[CAT].getvalue(),codec.catalog_template).wire.extra));self.assertEqual(built[B].getvalue(),sources[B].getvalue());self.assertEqual(built['owned.loader'].getvalue(),b'owned loader');raw=BytesIO();codec.read_member(built,fresh,member.key,raw,CFG,context=CTX);self.assertEqual(decode_png_rgba(image.decode(raw.getvalue(),image.image_config()).frames[0].png)[2],target)

    def test_byte_exact_noop_wrong_crc_loader_and_aliases(self):
        codec,sources=setup();index=codec.inspect(sources,CFG,context=CTX);outputs={n:BytesIO() for n in sources};codec.rebuild(sources,index,{},outputs,CFG,context=CTX);self.assertEqual({n:o.getvalue() for n,o in outputs.items()},{n:s.getvalue() for n,s in sources.items()})
        bad=dict(sources);bad['owned.loader']=BytesIO(b'wrong loader')
        with self.assertRaises(GameAssetError):codec.inspect(bad,CFG,context=CTX)
        bad=dict(sources);corrupt=bytearray(sources[A].getvalue());corrupt[-3]^=1;bad[A]=BytesIO(corrupt)
        with self.assertRaises(GameAssetError):codec.inspect(bad,CFG,context=CTX)
        with self.assertRaises(GameAssetError):codec.rebuild(sources,index,{},sources,CFG,context=CTX)
