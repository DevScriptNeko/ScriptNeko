"""Install both staged ZIPs under isolated user data and exercise a host."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from scriptneko.adapters.plugin_packages import PluginPackagesAdapter
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace,profile_capabilities,validate_profile_context
from scriptneko.sdk import (CodecRef,GameAssetRule,GamePackage,GameProfile,NativeFile,NativePackageContext,
                            decode_png_rgba,encode_rgba_png)
from tests.test_rewrite_unity_serialized import fixture,texture
from tests.test_unbound_i2_policy import fixture as i2_fixture

STAGE=Path(__file__).resolve().parents[1]/'plugins'
ASSET='A Space for the Unbound_Data/resources.assets'; RESOURCE=ASSET+'.resS'
PACKAGE='vn_unity_container:unbound-i2-en-package'; FORMAT='vn_unity_container:unbound-i2-en'


def archive(directory):
    data=BytesIO()
    with ZipFile(data,'w',compression=ZIP_DEFLATED) as out:
        for path in sorted(directory.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':
                out.writestr(path.relative_to(directory).as_posix(),path.read_bytes())
    return data.getvalue()


class Config:
    def __init__(self): self.lock=threading.RLock();self.value={'PLUGINS':{}}
    def get_all(self): return deepcopy(self.value)
    def update(self,value): self.value.update(deepcopy(value));return True


class ZipTests(unittest.TestCase):
    def test_isolated_zip_install_registration_and_synthetic_host(self):
        with tempfile.TemporaryDirectory(prefix='owned-unbound-zip-') as folder:
            root=Path(folder);bundled=root/'empty';bundled.mkdir()
            config=Config();formats=FormatRegistry();assets=GameAssetRegistry()
            manager=PluginManager(bundled,config_getter=config.get_all,data_root=root/'data')
            adapter=PluginPackagesAdapter(manager,config,formats=formats,game_assets=assets)
            try:
                for name in ('vn_unity_container','profile_unbound_en'):
                    preview=adapter.upload(1,BytesIO(archive(plugin_path(STAGE, name))))
                    result=adapter.install(1,preview['preview_id'])
                    self.assertEqual(result['plugin_id'],name);self.assertFalse(result['enabled'])
                    config.value['PLUGINS'][name]['enabled']=True
                engine=manager.load('vn_unity_container');profile_plugin=manager.load('profile_unbound_en')
                self.assertIn(PACKAGE,engine.package_codecs);self.assertIn(FORMAT,engine.formats)
                self.assertTrue(type(engine.package_codecs[PACKAGE]).__module__.startswith(manager.namespace+'_vn_unity_container'))
                registered=next(iter(profile_plugin.game_profiles.values()))
                self.assertEqual(registered.source_locales,('en',));self.assertEqual(registered.version,'1.0.0')
                self.assertEqual(len(registered.sources),200)
                self.assertEqual(sum(len(getattr(source,'files',(source,)))for source in registered.sources),300)
                self.assertEqual(profile_capabilities(registered,assets,formats),{'read':True,'write':True,'reason':None})
                validate_profile_context(registered,assets,NativePackageContext('en','pl'))
                pixels=bytes(range(16))
                image=texture(streamed=True,resource=RESOURCE,unity_version='2020.3.31f1',pixels=pixels)
                asset,_,_=fixture([(1681,114,i2_fixture()),(1682,28,image),(1683,1,b'opaque')],version=22,unity_version='2020.3.31f1')
                sidecar=b'GAP'+pixels+b'owned tail'
                group=GamePackage(ASSET,CodecRef(PACKAGE,'1.0.0',{'variant':'unbound-i2-en-2020-3-exact-pair-v1'}),
                    (NativeFile(ASSET,sha256(asset).hexdigest()),NativeFile(RESOURCE,sha256(sidecar).hexdigest())),
                    (GameAssetRule('dialogue/*.loca','dialogue',CodecRef(FORMAT,'1.0.0',{'variant':'unbound-i2-en-2020-3-v1'})),
                     GameAssetRule('class-28/*.texture2d','image',CodecRef('vn_unity_container:texture2d-raw','1.0.0',
                         {'variant':'texture2d-raw-player-inline-v1','unity_version':'2020.3.31f1'}))))
                profile=GameProfile('owned:zip','1.0.0','Owned','Unity','Owned',(group,),source_locales=('en',))
                work=create_workspace({ASSET:BytesIO(asset),RESOURCE:BytesIO(sidecar)},profile,root/'work',assets,formats,
                                      context=NativePackageContext('en','pl'),reserve_bytes=0)
                doc=next(a for a in work.manifest['assets'] if a['kind']=='dialogue')
                img=next(a for a in work.manifest['assets'] if a['kind']=='image')
                original=(work.root/doc['document_path']).read_bytes()
                parsed=formats.parse(FORMAT,original,{'variant':'unbound-i2-en-2020-3-v1'})
                text=formats.render(parsed,{parsed.units[0].key:'Owned text'},{'variant':'unbound-i2-en-2020-3-v1'})
                frame=img['frames'][0];w,h,rgba=decode_png_rgba((work.root/frame['image_path']).read_bytes())
                edited=bytearray(rgba);edited[0]^=1
                result=export_workspace(work.root,root/'out',assets,formats,
                    document_replacements={doc['document_path']:text},
                    image_replacements={frame['image_path']:encode_rgba_png(w,h,bytes(edited))},reserve_bytes=0)
                output_resource=(result.root/RESOURCE).read_bytes()
                self.assertTrue(output_resource.startswith(sidecar));self.assertGreater(len(output_resource),len(sidecar))
                self.assertNotEqual((result.root/ASSET).read_bytes(),asset)
            finally:
                adapter.close();manager.shutdown()


if __name__=='__main__':unittest.main()
