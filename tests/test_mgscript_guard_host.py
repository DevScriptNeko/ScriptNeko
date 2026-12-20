from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plugins.vn_mgscript_guard.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from scriptneko.sdk import NativePackageContext, PluginContext


class HostRoundTrip(unittest.TestCase):
    def test_owned_host_noop_edit_reimport_and_delta(self):
        raw=b'OutputLine(NULL, "ja", NULL, "en safe", Line_Normal);\nOutputLine(NULL, "ja2", NULL, "en [opaque]", Line_Normal);\n'
        name='game/story.txt';cfg={'variant':'outputline-plain-safe-v1','language':'en'}
        manifest={'id':'owned','name':'Owned test','version':'1.0.0','api_version':2,'min_sdk':'2.20.0',
                  'enabled_by_default':False,'capabilities':['game_profiles'],'game_profiles':['owned:test'],'game_profiles_file':'profiles.json'}
        src={'name':name,'sha256':sha256(raw).hexdigest(),
             'archive':{'codec_id':'vn_mgscript_guard:loose','version':'1.0.0','config':{'member_name':name}},
             'rules':[{'pattern':name,'kind':'dialogue','codec':{'codec_id':'vn_mgscript_guard:source','version':'1.0.0','config':cfg}}]}
        profile={'schema_version':1,'profiles':[{'profile_id':'owned:test','version':'1.0.0','name':'Owned',
                 'engine':'Synthetic MG','edition':'Synthetic','sources':[src]}]}
        context=PluginContext('vn_mgscript_guard');setup(context);assets,formats=GameAssetRegistry(),FormatRegistry()
        for item in context.archive_codecs.values():assets.register_archive_codec(item)
        for item in context.formats.values():formats.register(item)
        with TemporaryDirectory(prefix='guard-owned-') as tmp:
            root=Path(tmp);directory=root/'profile';directory.mkdir();(directory/'profiles.json').write_text(json.dumps(profile),encoding='utf8')
            product=read_profile_bundle(directory,manifest)[0]
            work=create_workspace({name:BytesIO(raw)},product,root/'work',assets,formats,
                   context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
            self.assertEqual(len(work.manifest['assets']),1);item=work.manifest['assets'][0]
            adapter=formats.get('vn_mgscript_guard:source');doc=adapter.parse((work.root/item['document_path']).read_bytes(),cfg)
            self.assertEqual([u.source for u in doc.units],['en safe'])
            noop=export_workspace(work.root,root/'noop',assets,formats,reserve_bytes=0);self.assertEqual((noop.root/name).read_bytes(),raw)
            edited=adapter.render(doc,{doc.units[0].key:'Owned target'},cfg)
            out=export_workspace(work.root,root/'out',assets,formats,reserve_bytes=0,document_replacements={item['document_path']:edited})
            native=(out.root/name).read_bytes();self.assertEqual(native,edited);self.assertIn(b'en [opaque]',native)
            freshprofile=replace(product,sources=(replace(product.sources[0],sha256=sha256(native).hexdigest()),))
            fresh=create_workspace({name:BytesIO(native)},freshprofile,root/'fresh',assets,formats,
                   context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
            again=adapter.parse((fresh.root/fresh.manifest['assets'][0]['document_path']).read_bytes(),cfg)
            self.assertEqual(again.units[0].source,'Owned target')
            delta,restore=BytesIO(),BytesIO();encode(BytesIO(raw),BytesIO(native),delta,original_size=len(raw),output_size=len(native))
            decode(BytesIO(raw),BytesIO(delta.getvalue()),restore,original_size=len(raw),output_size=len(native));self.assertEqual(restore.getvalue(),native)


if __name__=='__main__':unittest.main()
