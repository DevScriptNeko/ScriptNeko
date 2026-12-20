"""Synthetic-only Kindred combined-profile host coverage; no game files."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.profile_paths import bundled_plugins, plugin_path
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.sdk import PluginContext,NativePackageContext,encode_rgba_png,profile_from_dict
from tests.test_gierki_renpy_graphics_profiles import archive
from tests.test_rewrite_rpyc import fixture,say,text

ROOT=Path(__file__).resolve().parents[1]
VARIANT='rpyc-7.1.3.1092-unlocked-literals-v1'

class KindredCombined(unittest.TestCase):
    def test_exact_image_source_has_only_one_published_game_profile(self):
        """One game package owns this archive across its published revisions."""
        fingerprint='14a264d1d46e3235d892491ad372a61487184a4588e70a22eeed5fb54c273b60'
        owner = 'profile_kindred_spirits_graphics'
        variants = [
            ('exact-v1', '1.3.0'),
            ('exact-native-speakers-v2', '1.4.0'),
            ('native-speakers-and-prepared-movies', '1.5.0'),
            ('native-display-fields-and-prepared-movies', '1.6.0'),
            ('native-screens-common-and-prepared-movies', '1.7.0'),
        ]
        expected = [(f'{owner}:steam-windows-{suffix}', version) for suffix, version in variants]
        matches=[]
        for directory in bundled_plugins().values():
            manifest = json.loads((directory / 'plugin.json').read_bytes())
            if 'game_profiles_file' not in manifest:
                continue
            file = directory / manifest['game_profiles_file']
            data=json.loads(file.read_text(encoding='utf8'))
            if manifest['id'] == owner:
                self.assertEqual(manifest['game_profiles'], [pid for pid, _ in expected])
            for row in data.get('profiles',[]):
                for source in row.get('sources',[]):
                    if source.get('sha256') == fingerprint:
                        self.assertEqual(manifest['id'], owner)
                        self.assertEqual(source['name'], 'game/images.rpa')
                        matches.append((row['profile_id'], row['version']))
        self.assertEqual(matches, expected)

    def test_combined_owned_roundtrip_and_hidden_literal(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))
        raw=json.loads((plugin_path(ROOT / 'plugins', 'profile_kindred_spirits_graphics') / 'profiles.json').read_text(encoding='utf8'))['profiles'][0]
        scenario=next((s for s in raw['sources'] if s['name']=='game/scenario.rpa'),None)
        self.assertIsNotNone(scenario)
        self.assertEqual({r['pattern'] for r in scenario['rules']},{'*.rpyc','*.rpymc'})
        profile=profile_from_dict(raw)
        png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
        changed_png=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
        rpyc=fixture([say(text('Owned dialogue'))],variant=VARIANT)
        rpymc=fixture([say(text('Opaque %s')),say(text('Owned module'))],variant=VARIANT)
        originals={'game/images.rpa':archive([('own.png',png),('unselected.bin',b'opaque')]),
                   'game/icon.png':png,'game/scenario.rpa':archive([('own.rpyc',rpyc),('own.rpymc',rpymc)])}
        profile=replace(profile,sources=tuple(replace(s,sha256=sha256(originals[s.name]).hexdigest()) for s in profile.sources))
        assets,formats=GameAssetRegistry(),FormatRegistry();context=PluginContext('vn_renpy_container');setup(context)
        for c in context.archive_codecs.values():assets.register_archive_codec(c)
        for c in context.image_codecs.values():assets.register_image_codec(c)
        for c in context.formats.values():formats.register(c)
        with tempfile.TemporaryDirectory(prefix='kindred-owned-') as temp:
            base=Path(temp);p=create_workspace({k:BytesIO(v) for k,v in originals.items()},profile,base/'project',assets,formats,
                                               context=NativePackageContext('en','pl'),reserve_bytes=0)
            docs=[a for a in p.manifest['assets'] if a['kind']=='dialogue'];images=[a for a in p.manifest['assets'] if a['kind']=='image']
            self.assertEqual((len(docs),len(images)),(2,2))
            no_op=export_workspace(p.root,base/'same',assets,formats,reserve_bytes=0)
            for name,source in originals.items():self.assertEqual((no_op.root/name).read_bytes(),source)
            cfg={'variant':VARIANT}; module=formats.parse('vn_renpy_container:rpyc-editable',rpymc,cfg)
            self.assertEqual(len(module.units),1)
            self.assertIn('read_only_literal',[d.code for d in module.diagnostics])
            changed=formats.render(module,{module.units[0].key:'Changed module'},cfg)
            doc=next(d for d in docs if d['member_name']=='own.rpymc')
            image=next(i for i in images if i['source_name']=='game/images.rpa')
            out=export_workspace(p.root,base/'edited',assets,formats,
                document_replacements={doc['document_path']:changed},
                image_replacements={image['frames'][0]['image_path']:changed_png},reserve_bytes=0)
            source=next(s for s in profile.sources if s.name=='game/scenario.rpa')
            codec=assets.get_archive_codec(source.archive.codec_id,source.archive.version)
            with (out.root/source.name).open('rb') as stream:
                index=codec.inspect(stream,source.archive.config);sink=BytesIO()
                codec.read_member(stream,index,doc['member_key'],sink,source.archive.config)
                self.assertEqual(sink.getvalue(),changed)
            reread=formats.parse('vn_renpy_container:rpyc-editable',changed,cfg)
            self.assertEqual(reread.units[0].source,'Changed module')
            self.assertIn('read_only_literal',[d.code for d in reread.diagnostics])

if __name__=='__main__':unittest.main()
