"""Exact locale bindings for three data-only Japanese Ren'Py profiles."""

import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from tests.profile_paths import plugin_path
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources
from scriptneko.sdk import GameAssetError, NativePackageContext


ROOT = Path(__file__).resolve().parents[1] / 'plugins'


def load(plugin, suffix):
    folder = plugin_path(ROOT, plugin)
    manifest = json.loads((folder / 'plugin.json').read_bytes())
    profile, = (p for p in read_profile_bundle(folder, manifest) if p.profile_id == f'{plugin}:{suffix}')
    return manifest, profile


class JapaneseBranchTests(unittest.TestCase):
    def test_exact_japanese_branch_is_separate_from_base_rules(self):
        for game, prefix in [('distant_memorajo', 'tl/jp/'), ('expression_amrilato', 'tl/jp/'),
                             ('petals', 'tl/japanese/')]:
            with self.subTest(game=game):
                manifest, japanese = load(f'profile_{game}_japanese', 'steam-windows-japanese-exact-v1')
                _, base = load(f'profile_{game}_combined', 'base-literals-and-webp-v1')
                self.assertEqual(japanese.version, '1.0.0')
                self.assertFalse(manifest['enabled_by_default'])
                self.assertEqual(japanese.source_locales, ('ja',))
                self.assertEqual([(s.name, s.sha256) for s in japanese.sources],
                                 [(s.name, s.sha256) for s in base.sources])
                for source, old in zip(japanese.sources, base.sources, strict=True):
                    self.assertEqual(source.archive, old.archive)
                    self.assertEqual(tuple(r for r in source.rules if r.kind != 'dialogue'),
                                     tuple(r for r in old.rules if r.kind != 'dialogue'))
                script, = (s for s in japanese.sources if any(r.kind == 'dialogue' for r in s.rules))
                self.assertTrue(all(r.kind == 'dialogue' and r.pattern.startswith(prefix)
                                    and r.pattern.endswith(('.rpyc', '.rpymc'))
                                    and not any(c in r.pattern for c in '*?[') for r in script.rules))
                file, registry = Mock(), Mock()
                with self.assertRaises(GameAssetError) as error:
                    inspect_sources({script.name: file}, japanese, registry,
                                    context=NativePackageContext('en', 'pl'),
                                    selected_sources=[script.name], import_kinds=['dialogue'])
                self.assertEqual(error.exception.code, 'source_locale')
                self.assertEqual(file.method_calls, [])
                self.assertEqual(registry.method_calls, [])
