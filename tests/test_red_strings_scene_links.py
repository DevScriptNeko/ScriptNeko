# SPDX-License-Identifier: GPL-3.0-only
"""Owned Red Strings scene-link integration without original game assets."""
from io import BytesIO
import unittest

from plugins.vn_gamemaker_red_strings.scene_pair import LinkedEnglishPair, links_from_scenes
from plugins.vn_gamemaker_red_strings.scene_table import SceneTable, CONFIG
from scriptneko.sdk import GameAssetError, NativePackageContext


class LinkedEnglishSceneTests(unittest.TestCase):
    def test_duplicate_and_untagged_keys_never_inherit_actor(self):
        scenes = [b'[VAR:NF_Ada]%owned%[C&C]%neutral%[VAR:NF_Ada]%twice%',
                  b'%twice%[VAR:NF_Ada]%same%[VAR:NF_Bob]%same%']
        self.assertEqual(links_from_scenes(scenes), {'owned': 'Ada'})

    def test_native_export_keeps_sources_and_rejects_changed_speaker_context(self):
        pair = LinkedEnglishPair()
        config = {'variant': pair.variant}
        context = NativePackageContext('en', 'pl')
        scene = b'[VAR:NF_Ada]%owned%[C&C]%neutral%'
        original = {'lang_en.ini': b'%owned%\tOwned line.\r\n%neutral%\tNeutral.\r\n',
                    'lang_extra_en.ini': b'%other%\tOther.\r\n',
                    'Club/scene.ute': scene}
        streams = {name: BytesIO(value) for name, value in original.items()}
        index = pair.inspect(streams, config, context=context)
        projection = BytesIO()
        pair.read_member(streams, index, 'main', projection, config, context=context)
        adapter = SceneTable()
        doc = adapter.parse(projection.getvalue(), CONFIG)
        self.assertEqual([u.speaker for u in doc.units], ['Ada', None])
        edited = adapter.render(doc, {'owned': 'Changed.'}, CONFIG)
        outputs = {name: BytesIO() for name in original}
        pair.rebuild(streams, index, {'main': BytesIO(edited)}, outputs, config, context=context)
        self.assertEqual({n: s.getvalue() for n, s in outputs.items()},
                         dict(original, **{'lang_en.ini': original['lang_en.ini'].replace(b'Owned line.', b'Changed.')}))
        bad = edited.replace(b'"Ada"', b'"Bob"')
        with self.assertRaises(GameAssetError):
            pair.rebuild(streams, index, {'main': BytesIO(bad)},
                         {name: BytesIO() for name in original}, config, context=context)
