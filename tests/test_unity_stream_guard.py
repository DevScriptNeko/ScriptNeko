"""Synthetic-only guard checks for raw and BC3 package/bundle projections."""
from io import BytesIO
import os,unittest
from pathlib import Path
from scriptneko.sdk import GameAssetError,NativePackageContext
from plugins.vn_unity_container import texture_package,bundle_textures
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec,VARIANT as PACKAGE
from plugins.vn_unity_container.bundle_textures import UnityTextureBundleCodec,VARIANT as BUNDLE
from plugins.vn_unity_container.bc3_package import Bc3SerializedPackageCodec,VARIANT as BC3_PACKAGE
from plugins.vn_unity_container.bc3_bundle import Bc3UnityTextureBundleCodec,VARIANT as BC3_BUNDLE
from test_rewrite_unity_serialized import fixture,texture
from test_rewrite_unity_native_bundle import bundle
from test_rewrite_unity_bc3 import texture as bc3_texture,UNITY as BC3_UNITY

CTX=NativePackageContext('en','pl');VERSION='2018.4.9f1'
def sources(bc3=False):
    if bc3:
        a,_=bc3_texture(width=4,height=4,streamed=False);b,p=bc3_texture(width=4,height=4,streamed=True)
        version=BC3_UNITY
    else:
        a=texture(unity_version=VERSION);b=texture(streamed=True,unity_version=VERSION);p=bytes(range(16));version=VERSION
    asset,_,_=fixture([(1,28,a),(2,28,b),(3,1,b'owned')],unity_version=version)
    resource=b'GAP'+p+b'owned-tail'
    cfg={'variant':BC3_PACKAGE if bc3 else PACKAGE,'unity_version':version,'asset_file':'owned.assets','resource_files':['pixels.resS']}
    return asset,resource,cfg

def changed(raw,entry):
    value=bytearray(raw);value[len(entry.prefix)]^=1;return bytes(value)

class Guards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if 'SN_GUARD_STAGE' in os.environ:
            stage=Path(os.environ['SN_GUARD_STAGE']).resolve()
            if stage not in Path(texture_package.__file__).resolve().parents or stage not in Path(bundle_textures.__file__).resolve().parents:
                raise AssertionError('Not using isolated candidate files')
    def test_error_message_exists_in_every_locale(self):
        import json
        root=Path(__file__).resolve().parents[1];locales=list((root/'locales').glob('*.json'))
        self.assertGreaterEqual(len(locales),50)
        for path in locales:
            with self.subTest(locale=path.stem):
                messages=json.loads(path.read_text(encoding='utf8'))['messages']
                for key in ('gameAssets.streamWriteUnsupported','project.unsupportedFilesystem'):
                    self.assertTrue(isinstance(messages.get(key),str) and messages[key].strip())

    def test_raw_and_bc3_package(self):
        for bc3 in (False,True):
            with self.subTest(bc3=bc3):
                asset,resource,cfg=sources(bc3);codec=Bc3SerializedPackageCodec() if bc3 else SerializedTexturePackageCodec()
                inp={'owned.assets':BytesIO(asset),'pixels.resS':BytesIO(resource)};idx=codec.inspect(inp,cfg,context=CTX)
                self.assertEqual(len(idx.members),2)
                inline=next(m for m in idx.members if not m.state.layout.stream_path);streamed=next(m for m in idx.members if m.state.layout.stream_path)
                bodies={}
                for m in idx.members:
                    o=BytesIO();codec.read_member(inp,idx,m.key,o,cfg,context=CTX);bodies[m.key]=o.getvalue()
                def rebuild(replacements):
                    out={n:BytesIO() for n in inp};codec.rebuild(inp,idx,replacements,out,cfg,context=CTX);return out
                out=rebuild({});self.assertEqual((out['owned.assets'].getvalue(),out['pixels.resS'].getvalue()),(asset,resource))
                out=rebuild({streamed.key:BytesIO(bodies[streamed.key])});self.assertEqual(out['owned.assets'].getvalue(),asset)
                out=rebuild({inline.key:BytesIO(changed(bodies[inline.key],inline.state))});self.assertNotEqual(out['owned.assets'].getvalue(),asset)
                out={n:BytesIO() for n in inp}
                with self.assertRaises(GameAssetError) as cm:codec.rebuild(inp,idx,{streamed.key:BytesIO(changed(bodies[streamed.key],streamed.state))},out,cfg,context=CTX)
                self.assertEqual(cm.exception.code,'stream_write_unsupported');self.assertTrue(all(o.getvalue()==b'' for o in out.values()))
    def test_raw_and_bc3_bundle(self):
        for bc3 in (False,True):
            with self.subTest(bc3=bc3):
                asset,resource,cfg=sources(bc3);version=cfg['unity_version']
                raw=bundle([('owned.assets',asset),('pixels.resS',resource)],method=0,version=6,engine=version)
                codec=Bc3UnityTextureBundleCodec() if bc3 else UnityTextureBundleCodec();params={'variant':BC3_BUNDLE if bc3 else BUNDLE}
                idx=codec.inspect(BytesIO(raw),params);self.assertEqual(len(idx.members),2)
                def entry(m):return idx.state.groups[m.state.group].texture_index.member(m.state.member_key).state
                inline=next(m for m in idx.members if not entry(m).layout.stream_path);streamed=next(m for m in idx.members if entry(m).layout.stream_path)
                bodies={}
                for m in idx.members:
                    o=BytesIO();codec.read_member(BytesIO(raw),idx,m.key,o,params);bodies[m.key]=o.getvalue()
                out=BytesIO();codec.rebuild(BytesIO(raw),idx,{},out,params);self.assertEqual(out.getvalue(),raw)
                out=BytesIO();codec.rebuild(BytesIO(raw),idx,{streamed.key:BytesIO(bodies[streamed.key])},out,params);self.assertEqual(out.getvalue(),raw)
                out=BytesIO();codec.rebuild(BytesIO(raw),idx,{inline.key:BytesIO(changed(bodies[inline.key],entry(inline)))},out,params);self.assertNotEqual(out.getvalue(),raw)
                out=BytesIO()
                with self.assertRaises(GameAssetError) as cm:codec.rebuild(BytesIO(raw),idx,{streamed.key:BytesIO(changed(bodies[streamed.key],entry(streamed)))},out,params)
                self.assertEqual(cm.exception.code,'stream_write_unsupported');self.assertEqual(out.getvalue(),b'')
if __name__=='__main__':unittest.main(verbosity=2)
