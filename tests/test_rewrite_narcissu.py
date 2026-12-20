# SPDX-License-Identifier: GPL-3.0-only
"""Owned plain Ponscripter fixtures; never reads a local game installation."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from tests.profile_paths import plugin_path
from plugins.vn_ponscripter.narcissu_scenario import PlainPonscripterLiterals, VARIANT, VOICE_VARIANT
from plugins.vn_ponscripter.plugin import setup
from scriptneko.sdk import FormatError, PluginContext, NativePackageContext, encode_rgba_png, profile_from_dict
from scriptneko.sdk.testing import exercise
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.formats import FormatRegistry
from hashlib import sha256

CONFIG = {'variant': VARIANT, 'encoding': 'utf-8',
          'sections': [{'start_label': 'english', 'end_label': 'other'}]}
RAW = (b'*define\r\ntextgosub *owned_click\r\nclickstr "",2\r\n'
       b'*english\r\n^Hello ~i~world~i~^@^Again.\\\r\n'
       b'^#ffffff!s20 Red. /\r\n^Hash #1 route.\\\r\n'
       b'csel ^Menu label^,*choice,\r\n  ^Another menu^,*other\r\n'
       b'mov $caption,"Opaque command"\r\n*other\r\n^Other branch.\\\r\n')


class NarcissuLiteralTests(unittest.TestCase):
    def setUp(self):
        self.adapter = PlainPonscripterLiterals()
        self.document = self.adapter.parse(RAW, CONFIG)

    def test_explicit_sections_exclude_commands_menus_and_other_language(self):
        values = [unit.source for unit in self.document.units]
        self.assertEqual(values, ['Hello', 'world', 'Again.', 'Red.', 'Hash', '1 route.'])
        self.assertEqual(self.adapter.render(self.document, {}, CONFIG), RAW)
        self.assertEqual(self.adapter.render(self.document, {unit.key:unit.source for unit in self.document.units}, CONFIG), RAW)

    def test_growth_unicode_shorter_empty_preserve_all_unselected_bytes(self):
        key, start, end = self.document.state.spans[1]
        for target in ('Owned Polish Łódź 漢字.', 'X', ''):
            with self.subTest(target=target):
                output = self.adapter.render(self.document, {key:target}, CONFIG)
                expected = (self.document.state.text[:start] + target + self.document.state.text[end:]).encode('utf-8')
                self.assertEqual(output, expected)
                parsed = self.adapter.parse(output, CONFIG)
                expected_units = [(unit.key, target if unit.key == key else unit.source) for unit in self.document.units]
                self.assertEqual([(unit.key, unit.source) for unit in parsed.units], [(key,value) for key,value in expected_units if value])

    def test_reserved_syntax_cannot_become_executable_or_change_text_controls(self):
        key = self.document.units[0].key
        for target in ('^goto *other', 'line\ncommand', '@', '\\', '~b~', '#ffffff', '{%1}', '!s0', ' leading', 'trailing ', 'end/', '\x00', '\ud800'):
            with self.subTest(target=ascii(target)), self.assertRaises(FormatError):
                self.adapter.render(self.document, {key:target}, CONFIG)

    def test_literal_hash_cannot_become_a_colour_via_an_adjacent_edit(self):
        unit = next(unit for unit in self.document.units if unit.source == '1 route.')
        with self.assertRaises(FormatError):
            self.adapter.render(self.document, {unit.key:'aabbcc'}, CONFIG)

    def test_configuration_and_snapshot_forgery_are_rejected(self):
        with self.assertRaises(FormatError):
            self.adapter.render(replace(self.document, units=()), {}, CONFIG)
        with self.assertRaises(FormatError):
            self.adapter.render(replace(self.document, state=None), {}, CONFIG)
        with self.assertRaises(FormatError):
            self.adapter.render(self.document, {'unknown':'Owned'}, CONFIG)
        for config in ({}, CONFIG | {'encoding':'cp932'}, CONFIG | {'sections':[]},
                       CONFIG | {'sections':[{'start_label':'absent','end_label':None}]},
                       CONFIG | {'sections':CONFIG['sections'] * 2},
                       CONFIG | {'sections':[{'start_label':'other','end_label':'english'}]}):
            with self.subTest(config=config), self.assertRaises(FormatError):
                self.adapter.parse(RAW,config)

    def test_unknown_or_changed_host_interpretation_requires_a_new_variant(self):
        for raw in (RAW.replace(b'textgosub *owned_click',b'; no binding'),
                    RAW.replace(b'clickstr "",2',b'clickstr "x",2'),
                    RAW+b'clickstr "x",2\n', RAW+b'textgosub *another\n',
                    RAW+b'defsub clickstr\n', RAW+b'*english\n',
                    RAW.replace(b'Hello',b'~unterminated'), RAW+b'\x00', b'\xff'):
            with self.subTest(raw=raw[:15]), self.assertRaises(FormatError):
                self.adapter.parse(raw,CONFIG)

    def test_bom_and_lf_are_retained(self):
        raw = b'\xef\xbb\xbf'+RAW.replace(b'\r\n',b'\n')
        document=self.adapter.parse(raw,CONFIG)
        output=self.adapter.render(document,{document.units[0].key:'Owned'},CONFIG)
        self.assertTrue(output.startswith(b'\xef\xbb\xbf'))
        self.assertNotIn(b'\r',output)


    def test_exact_same_slot_voice_cue_cannot_cross_commands_or_labels(self):
        raw = (b'*define\ntextgosub *owned_click\nclickstr "",2\n'
               b'dwave 1,"w2/1/Outside_0001.ogg"\n*english\n^No external cue.\n'
               b'dwave 1,"w2\\1\\Owned-0002.ogg"\n; comment only\n\n^Named ~i~speech.\n'
               b'dwave 1,"w2/2/Mismatch_0001.ogg"\n^Different slot.\n'
               b'dwave 1,"w2/1/Stale_0001.ogg"\ndwavestop 1\n^Stopped.\n'
               b';dwave 0,"w2/0/Comment_0001.ogg"\n^Comment only.\n'
               b'if %1=1 dwave 1,"w2/1/Branch_0001.ogg"\n^Conditional.\n'
               b'*other\n^Unselected.\n')
        config = CONFIG | {'variant': VOICE_VARIANT}
        doc = self.adapter.parse(raw, config)
        self.assertEqual([u.speaker for u in doc.units], [None, 'Owned', 'Owned', None, None, None, None])
        old = self.adapter.parse(raw, CONFIG)
        self.assertTrue(all(u.speaker is None for u in old.units))
        self.assertEqual(self.adapter.render(doc, {}, config), raw)
        u = next(u for u in doc.units if u.speaker)
        edited = self.adapter.render(doc, {u.key: 'Changed name cue'}, config)
        fresh = next(x for x in self.adapter.parse(edited, config).units if x.key == u.key)
        self.assertEqual((fresh.source, fresh.speaker), ('Changed name cue', 'Owned'))


    def test_overridden_voice_command_requires_exact_wrapper_pin(self):
        wrapper = b'*dwave\ngetparam %1,$1\n_dwave %1,$1\nreturn\n'
        raw = (b'*define\ntextgosub *owned_click\nclickstr "",2\ndefsub dwave\n'
               + wrapper + b'*english\ndwave 1,"w2/1/Owned-0002.ogg"\n^Named.\n*other\n')
        config = CONFIG | {'variant': VOICE_VARIANT}
        with self.assertRaises(FormatError):
            self.adapter.parse(raw, config)
        pinned = config | {'voice_binding_sha256': sha256(wrapper).hexdigest()}
        self.assertEqual(self.adapter.parse(raw, pinned).units[0].speaker, 'Owned')
        with self.assertRaises(FormatError):
            self.adapter.parse(raw.replace(b'_dwave %1,$1', b'_dwave %2,$1'), pinned)

    def test_public_setup_registers_separate_adapter_and_raster(self):
        context=PluginContext('vn_ponscripter');setup(context)
        self.assertIn('vn_ponscripter:umineko-wh-en',context.formats)
        self.assertIn(self.adapter.format_id,context.formats)
        raster=context.image_codecs['vn_ponscripter:raster']
        png=encode_rgba_png(1,1,b'\x01\x02\x03\xff')
        image=raster.decode(png,{'format':'png'})
        self.assertEqual(raster.encode(image,{}, {'format':'png'}),png)
        self.assertEqual(exercise(context,formats=[(self.adapter.format_id,RAW,CONFIG,{})])[0],RAW)

    def test_owned_host_workspace_import_edit_export_and_passthrough(self):
        from test_rewrite_nsa_nbz import fixture
        png=encode_rgba_png(2,1,b'\x01\x02\x03\xff'*2)
        archive=fixture([('owned.png',png,4,None),('opaque.bin',b'Owned opaque payload',0,None)])
        context=PluginContext('vn_ponscripter');setup(context)
        assets,formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        for adapter in context.formats.values(): formats.register(adapter)
        ref=lambda identity,config:{'codec_id':identity,'version':'1.0.0','config':config}
        profile=profile_from_dict({'profile_id':'profile_narcissu_1_2:owned','version':'1.0.0','name':'Owned fixture','engine':'Owned Ponscripter','edition':'Synthetic',
            'sources':[{'name':'owned.utf','sha256':sha256(RAW).hexdigest(),'archive':ref('vn_ponscripter:loose',{'member_name':'owned.utf'}),
                        'rules':[{'pattern':'owned.utf','kind':'dialogue','codec':ref(self.adapter.format_id,CONFIG)}]},
                       {'name':'owned.nsa','sha256':sha256(archive).hexdigest(),'archive':ref('vn_ponscripter:nsa-nbz',{'variant':'plain-nsa-nbz-bzip2-v1'}),
                        'rules':[{'pattern':'owned.png','kind':'image','codec':ref('vn_ponscripter:raster',{'format':'png'})},{'pattern':'*','kind':'passthrough','codec':None}]}]})
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            workspace=create_workspace({'owned.utf':BytesIO(RAW),'owned.nsa':BytesIO(archive)},profile,root/'workspace',assets,formats,
                                       context=NativePackageContext('en','pl'),reserve_bytes=0)
            self.assertEqual(sorted(item['kind'] for item in workspace.manifest['assets']),['dialogue','image'])
            noop=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((noop.root/'owned.utf').read_bytes(),RAW)
            self.assertEqual((noop.root/'owned.nsa').read_bytes(),archive)
            changed=self.adapter.render(self.document,{self.document.units[0].key:'Owned longer Polish Łódź'},CONFIG)
            changed_png=encode_rgba_png(2,1,b'\xff\x02\x03\xff'+b'\x01\x02\x03\xff')
            dialogue=next(item for item in workspace.manifest['assets'] if item['kind']=='dialogue')
            image=next(item for item in workspace.manifest['assets'] if item['kind']=='image')
            output=export_workspace(workspace.root,root/'edited',assets,formats,
                                    document_replacements={dialogue['document_path']:changed},
                                    image_replacements={image['frames'][0]['image_path']:changed_png},reserve_bytes=0)
            self.assertEqual((output.root/'owned.utf').read_bytes(),changed)
            codec=context.archive_codecs['vn_ponscripter:nsa-nbz']
            with (output.root/'owned.nsa').open('rb') as stream:
                index=codec.inspect(stream,{'variant':'plain-nsa-nbz-bzip2-v1'})
                for member in index.members:
                    data=BytesIO();codec.read_member(stream,index,member.key,data,{'variant':'plain-nsa-nbz-bzip2-v1'})
                    self.assertEqual(data.getvalue(),changed_png if member.name=='owned.png' else b'Owned opaque payload')

    def test_real_profile_is_inert_pinned_and_selects_only_qualified_rasters(self):
        from plugin_manifest import validate_manifest
        from scriptneko.game_assets.profile_bundle import read_profile_bundle
        from scriptneko.game_assets.catalog import read_profile_catalog
        root=plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_narcissu_1_2')
        manifest=json.loads((root/'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertNotIn('entrypoint',manifest)
        profiles=read_profile_bundle(root,manifest)
        catalog=read_profile_catalog({'path':root,'manifest':manifest})
        self.assertEqual(set(catalog),{profile.profile_id for profile in profiles})
        self.assertEqual(len(profiles),4)
        current = [profile for profile in profiles if profile.profile_id.endswith('-native-v3')]
        self.assertEqual({profile.source_locales for profile in current}, {('en',), ('ja',)})
        for profile in current:
            is_english = profile.source_locales == ('en',)
            self.assertEqual(profile.version, '3.1.2' if is_english else '3.1.1')
            scenario = next(source for source in profile.sources if source.name == '0.utf')
            self.assertEqual(scenario.rules[0].codec.config.get('couple_footer_measurement'), True if is_english else None)
            self.assertEqual({source.name for source in profile.sources},
                             {'0.utf', 'arc.nsa', 'arc1.nsa', 'cursor0.bmp', 'narci2.exe'})
            images = [rule for source in profile.sources for rule in source.rules if rule.kind == 'image']
            self.assertTrue(images)
            self.assertTrue(all(rule.codec.codec_id == 'vn_narcissu_native:magic-first-lossless-raster'
                                for rule in images))
        profiles = [profile for profile in profiles if profile.profile_id.endswith('-graphics-v1')]
        self.assertEqual(len(profiles),2)
        self.assertEqual({profile.source_locales for profile in profiles},{('en',),('ja',)})
        for profile in profiles:
            self.assertEqual({source.name for source in profile.sources},{'0.utf','arc.nsa','arc1.nsa','cursor0.bmp'})
            rules=[rule for source in profile.sources for rule in source.rules if rule.kind=='image']
            self.assertEqual(len(rules),6)
            self.assertEqual({rule.pattern for rule in rules},{'*.jpg','*.png','*.bmp','cursor0.bmp'})
            self.assertTrue(all(rule.codec.codec_id=='vn_ponscripter:raster' for rule in rules))
        en=next(profile for profile in profiles if profile.source_locales==('en',))
        ja=next(profile for profile in profiles if profile.source_locales==('ja',))
        self.assertEqual(en.sources[1:],ja.sources[1:])
        en_sections=en.sources[0].rules[0].codec.config['sections']
        ja_sections=ja.sources[0].rules[0].codec.config['sections']
        self.assertEqual(ja_sections[0]['start_label'],en_sections[0]['end_label'])
        self.assertEqual(ja_sections[0]['end_label'],en_sections[1]['start_label'])


if __name__ == '__main__':
    unittest.main()
