"""GPL-3.0-only. Owned exact G00 profile/host fixtures; no installed-game I/O."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from jsonschema import Draft202012Validator
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.game_patches.delta import decode as delta_decode, encode as delta_encode
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, decode_png_rgba, encode_rgba_png, profile_to_dict
from tests.test_gry5_graphics_profiles import ROOT, current, matches


class HarmoniaGraphicsProfile(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No providers')))
        from plugins.vn_reallive.plugin import setup as setup_g00
        context = PluginContext('vn_reallive'); setup_g00(context)
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values(): self.assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): self.assets.register_image_codec(codec)

    def test_harmonia_inert_siglus_family_catalog_and_exact_native_sources(self):
        folder, manifest, profile = current('profile_harmonia_graphics')
        validate_manifest(manifest)
        self.assertEqual({p.name for p in folder.iterdir()}, {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        self.assertEqual((manifest['api_version'], manifest['min_sdk']), (2, '2.20.0'))
        self.assertIs(manifest['enabled_by_default'], False)
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertNotIn('entrypoint', manifest); self.assertNotIn('dependencies', manifest)
        Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text('utf-8'))).validate(profile_to_dict(profile))
        header = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
        self.assertEqual({k: header[k] for k in HEADER_FIELDS}, {k: getattr(profile, k) for k in HEADER_FIELDS})
        self.assertEqual((header['platform'], header['distribution']), ('windows', 'steam'))
        self.assertIn('Siglus/G00', profile.engine)
        self.assertEqual(profile_capabilities(profile, self.assets, self.formats), {'read': True, 'write': True, 'reason': None})
        self.assertEqual(len({s.name for s in profile.sources}), len(profile.sources))
        for source in profile.sources:
            self.assertTrue(source.name.startswith('g00/') and source.name.endswith('.g00'))
            self.assertRegex(source.sha256, r'^[a-f0-9]{64}$')
            self.assertEqual((source.archive.codec_id, source.archive.version, dict(source.archive.config)),
                ('vn_reallive:single-file', '1.0.0', {'member_name': source.name}))
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertEqual((rule.kind, rule.excludes), ('image', ()))
            self.assertTrue(matches(rule, source.name)); self.assertFalse(matches(rule, source.name + '.foreign'))
            self.assertFalse(any(c in rule.pattern for c in '*?'))
            self.assertIn((rule.codec.codec_id, rule.codec.version), {('vn_reallive:g00', '1.0.1'), ('vn_reallive:g00-extended', '1.0.0')})

    def test_harmonia_all_selected_native_routes_generated_host_edit_metadata_and_delta(self):
        from tests.test_rewrite_g00 import type0, type2
        from tests.test_rewrite_g00_extended import regions, linked, sparse
        profile = current('profile_harmonia_graphics')[2]
        first = {}
        for source in profile.sources: first.setdefault(source.rules[0].codec.config['variant'], source)
        originals, selected = {}, []
        for variant, source in first.items():
            if variant == 'g00-type0-v1': raw = type0()
            elif variant == 'g00-type2-single-region-v1': raw = type2()
            elif variant == 'g00-type2-linked-regions-v1': raw = linked()
            elif variant == 'g00-type2-sparse-regions-v1': raw = sparse()
            else: raw = regions()
            originals[source.name] = raw
            selected.append(replace(source, sha256=sha256(raw).hexdigest()))
        owned = replace(profile, sources=tuple(selected))
        with tempfile.TemporaryDirectory(prefix='sn-owned-gry5-g00-') as temporary:
            root = Path(temporary)
            workspace = create_workspace({n: BytesIO(raw) for n, raw in originals.items()}, owned, root / 'workspace', self.assets, self.formats,
                context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), len(selected))
            manifest_pin = sha256((workspace.root / 'workspace.json').read_bytes()).hexdigest()
            noop = export_workspace(workspace.root, root / 'noop', self.assets, self.formats, reserve_bytes=0)
            self.assertEqual({n: (noop.root / n).read_bytes() for n in originals}, originals)
            image_targets, wanted = {}, {}
            for asset in workspace.manifest['assets']:
                source = next(s for s in selected if s.name == asset['source_name'])
                ref = source.rules[0].codec
                doc = self.assets.decode(ref.codec_id, originals[source.name], ref.config, version=ref.version)
                first_frame = doc.frames[0]
                width, height, pixels = decode_png_rgba(first_frame.png)
                # All owned fixture first frames begin with a proven stored pixel.
                group = [first_frame]
                if getattr(doc.state, 'native', None) is not None:
                    native = doc.state.native
                    plane = native.planes[first_frame.state[0]]
                    owner = plane.alias_of if plane.alias_of >= 0 else plane.ordinal
                    group = [f for f in doc.frames if
                        (native.planes[f.state[0]].alias_of if native.planes[f.state[0]].alias_of >= 0 else f.state[0]) == owner
                        and f.state[3:] == first_frame.state[3:]]
                requested = {}
                for frame in group:
                    fw, fh, rgba = decode_png_rgba(frame.png)
                    changed = bytes([rgba[0] ^ 1]) + rgba[1:]
                    path = next(f['image_path'] for f in asset['frames'] if f['frame_id'] == frame.frame_id)
                    image_targets[path] = encode_rgba_png(fw, fh, changed)
                    requested[frame.frame_id] = changed
                wanted[source.name] = (doc, requested)
            exported = export_workspace(workspace.root, root / 'edited', self.assets, self.formats,
                image_replacements=image_targets, reserve_bytes=0)
            for source in selected:
                raw = originals[source.name]; target = (exported.root / source.name).read_bytes()
                self.assertNotEqual(raw, target)
                doc, requested = wanted[source.name]; ref = source.rules[0].codec
                updated = self.assets.decode(ref.codec_id, target, ref.config, version=ref.version)
                self.assertEqual([(f.frame_id, f.width, f.height, f.state) for f in doc.frames],
                    [(f.frame_id, f.width, f.height, f.state) for f in updated.frames])
                for old, new in zip(doc.frames, updated.frames):
                    self.assertEqual(decode_png_rgba(new.png)[2], requested.get(old.frame_id, decode_png_rgba(old.png)[2]))
                delta = BytesIO(); delta_encode(BytesIO(raw), BytesIO(target), delta, original_size=len(raw), output_size=len(target))
                restored = BytesIO(); delta_decode(BytesIO(raw), BytesIO(delta.getvalue()), restored, original_size=len(raw), output_size=len(target))
                self.assertEqual(restored.getvalue(), target)
            self.assertEqual(sha256((workspace.root / 'workspace.json').read_bytes()).hexdigest(), manifest_pin)

    def test_harmonia_foreign_source_is_refused_before_native_transport(self):
        profile = current('profile_harmonia_graphics')[2]
        source = profile.sources[0]
        codec = self.assets.get_archive_codec(source.archive.codec_id, source.archive.version)
        with patch.object(codec, 'inspect', side_effect=AssertionError('Foreign source parsed')):
            with self.assertRaises(GameAssetError) as caught:
                inspect_sources({source.name: BytesIO(b'Owned foreign G00')}, profile, self.assets,
                    context=NativePackageContext('en', 'pl'), selected_sources=[source.name], import_kinds=['image'])
        self.assertEqual(caught.exception.code, 'source_fingerprint')


if __name__ == "__main__":
    unittest.main()
