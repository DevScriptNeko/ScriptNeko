# SPDX-License-Identifier: GPL-3.0-only
"""Owned synthetic inputs for Homicipher 1.2. No installed game required."""
from dataclasses import replace
import unittest

from plugins.resource_homicipher_en.full import EnglishFull, FULL
from plugins.resource_homicipher_en.icons import Icons, ICO_HEADER
from scriptneko.sdk import FormatError, GameAssetError, encode_rgba_png, decode_png_rgba
import json
from pathlib import Path
import plugins
from plugin_manifest import validate_manifest
from scriptneko.game_assets.profile_bundle import read_profile_bundle


class HomicipherEnglish(unittest.TestCase):
    def test_speaker_survives_continuation_and_conditional_glyphs(self):
        src = (b'[CN11]\n[EN t="One"]\n[if exp="f.lg == true"][WO id="T009" t="xyz"][endif]\n'
               b'[NEE]\n[EN t="Two"]\n[NE]\n[EN t="Panel"]\n'
               b'[if exp="f.mode"]\n[CN95]\n[else]\n[CN11]\n[endif]\n[EN t="Three"]\n'
               b'[CN98]\n[EN t="Hidden"]\n[CN97]\n[EN t="Hidden"]')
        codec = EnglishFull()
        doc = codec.parse(src,FULL)
        self.assertEqual([u.speaker for u in doc.units],['sf.C11','sf.C11',None,'sf.C11',None,None])
        self.assertEqual(codec.render(doc, {doc.units[1].key:'Edit'}, FULL),src.replace(b'Two',b'Edit'))

    def test_control_join_does_not_infer_speaker(self):
        src = b'[if exp="flag"]\n[CN12]\n[else]\n[CN11]\n[endif]\n[EN t="Question"]'
        self.assertIsNone(EnglishFull().parse(src,FULL).units[0].speaker)

    def test_names_and_ui_are_inert(self):
        src = (b'[if exp="sf.lang == 1"]\n[houT t="Outside"]\n[endif]\n'
               b'[if exp="sf.lang == 2"]\n[iscript]\nsf.C11 = \'Hero\'\nsf.x = \'Hidden\'\n[endscript]\n'
               b'[houT t="Top<br>Bottom"]\n[endif]\n[ENv t="tf.LA = sf.C11 + \' test\'"]\n')
        codec = EnglishFull()
        doc = codec.parse(src,FULL)
        self.assertEqual([u.source for u in doc.units],['Hero','Top','Bottom','test'])
        self.assertEqual(codec.render(doc,{},FULL),src)
        self.assertEqual(codec.render(doc,{doc.units[1].key:'A'},FULL),src.replace(b'Top',b'A'))
        for invalid in ("x' + name", 'x\n', '[tag]', 'a%t', '&x', '<br>', '"'):
            with self.assertRaises(FormatError):
                codec.render(doc,{doc.units[0].key:invalid},FULL)
        with self.assertRaises(FormatError):
            codec.render(replace(doc,state=()),{},FULL)

    def test_icon_alpha_mask_and_exact_color(self):
        raw = ICO_HEADER + bytes([1,2,3,255])*16384 + bytes(2048)
        codec = Icons()
        config = {'format':'ico'}
        doc = codec.decode(raw,config)
        self.assertEqual(codec.encode(doc,{},config),raw)
        pixels = bytes([45,52,29,255])*16384
        result = codec.encode(doc,{'ico':encode_rgba_png(128,128,pixels)},config)
        self.assertEqual(decode_png_rgba(codec.decode(result,config).frames[0].png)[2],pixels)
        self.assertEqual(result[-2048:],raw[-2048:])
        with self.assertRaises(GameAssetError):
            codec.encode(doc,{'ico':encode_rgba_png(128,128,bytes(65536))},config)

    def test_active_providers(self):
        folder = Path(plugins.__file__).resolve().parent / 'games/steam-2302660-homicipher/en'
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        profiles = read_profile_bundle(folder, manifest)
        profile = next(p for p in profiles if p.profile_id.endswith('english-names-ui-art'))
        self.assertEqual(profile.version, '1.2.0')
        self.assertEqual(profile.profile_id, 'profile_homicipher_en:steam-2302660-english-names-ui-art')
