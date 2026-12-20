"""Multi-file native packages use the same lifecycle as independent archives."""
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources
from scriptneko.sdk import (ArchiveIndex, ArchiveMember, CodecRef, GameAssetError, GameAssetRule,
                            GamePackage, GameProfile, NativeFile, NativePackageContext, PluginContext,
                            native_context_to_dict, profile_from_dict, profile_to_dict)
from test_game_asset_workspace import TextCodec
import test_plugin_app as fixture
import test_game_asset_imports as native_fixture
from time import monotonic, sleep
from uuid import uuid4


class Package:
    api_version, codec_id, version, can_write = 2, 'fixture:package', '1.0.0', True
    broken = False
    def validate_context(self, config, *, context):
        native_context_to_dict(context)

    def _checked_context(self, index, context):
        pair = native_context_to_dict(context)
        if index.state != (pair['source_locale'], pair['target_locale']):
            raise GameAssetError('conflict', 'Native fixture context changed')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        if set(sources) != {'index.bin', 'payload.bin', 'manifest.json'}:
            raise GameAssetError('package_incomplete', 'Every native package input is required')
        index = json.loads(sources['index.bin'].read())
        payload = sources['payload.bin'].read()
        evidence = json.loads(sources['manifest.json'].read())
        if evidence != {'sha256': sha256(payload).hexdigest(), 'size': len(payload)} or sum(index.values()) != len(payload):
            raise GameAssetError('integrity', 'Native cross-file evidence differs')
        pair = native_context_to_dict(context)
        return ArchiveIndex(self.codec_id, tuple(ArchiveMember(str(i), name, size) for i, (name, size) in enumerate(index.items())),
                            (pair['source_locale'], pair['target_locale']))

    def read_member(self, sources, index, key, output, config, *, context):
        self._checked_context(index, context)
        member = index.member(key)
        offset = sum(item.size for item in index.members[:int(key)])
        sources['payload.bin'].seek(offset)
        output.write(sources['payload.bin'].read(member.size))

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self._checked_context(index, context)
        payload, sizes = b'', {}
        for member in index.members:
            part = io.BytesIO()
            self.read_member(sources, index, member.key, part, config, context=context)
            raw = replacements[member.key].read() if member.key in replacements else part.getvalue()
            sizes[member.name] = len(raw)
            payload += raw
        outputs['index.bin'].write(json.dumps(sizes).encode())
        outputs['payload.bin'].write(payload)
        outputs['manifest.json'].write(json.dumps({'sha256': ('0' * 64 if self.broken else sha256(payload).hexdigest()), 'size': len(payload)}).encode())


def inputs():
    text = b'[{"speaker":"Player","text":"Original","command":7}]'
    payload = text + b'unchanged'
    return {'index.bin': json.dumps({'story.cst': len(text), 'opaque.bin': 9}).encode(),
            'payload.bin': payload,
            'manifest.json': json.dumps({'sha256': sha256(payload).hexdigest(), 'size': len(payload)}).encode()}


def profile(raw):
    return GameProfile('fixture:group', '1.0.0', 'Package', 'Engine', 'Edition', (
        GamePackage('index.bin', CodecRef('fixture:package', '1.0.0'),
            tuple(NativeFile(name, sha256(value).hexdigest()) for name, value in raw.items()), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),
                GameAssetRule('*', 'passthrough'))),))


class NativePackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.native_context = NativePackageContext('en', 'pl')
        self.registry = GameAssetRegistry()
        self.codec = Package()
        self.registry.register_package_codec(self.codec)
        self.formats = FormatRegistry()
        self.formats.register(TextCodec())
        self.raw = inputs()
        self.profile = profile(self.raw)

    def streams(self):
        return {name: io.BytesIO(raw) for name, raw in self.raw.items()}

    def test_profile_snapshot_schema_and_public_registration(self):
        from jsonschema import Draft202012Validator
        canonical = profile_to_dict(self.profile)
        self.assertEqual(profile_from_dict(canonical), self.profile)
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-profile-v1.schema.json').read_text())
        Draft202012Validator(schema).validate(canonical)
        context = PluginContext('fixture', Path(self.temp.name))
        context.register_package_codec(self.codec)
        self.assertEqual(context.package_codecs, {self.codec.codec_id: self.codec})

    def test_missing_member_of_selected_group_fails_before_input_reads(self):
        class Unreadable:
            def seek(self, *args):
                self.fail('Incomplete package touched native input')
        with self.assertRaises(GameAssetError) as caught:
            inspect_sources({'index.bin': Unreadable()}, self.profile, self.registry, selected_sources=['index.bin'], context=self.native_context)
        self.assertEqual(caught.exception.code, 'package_incomplete')

    def test_noop_and_changed_native_package_preserve_members_and_cross_file_evidence(self):
        imported = create_workspace(self.streams(), self.profile, self.root / 'work', self.registry, self.formats, reserve_bytes=0, context=self.native_context)
        self.assertEqual(len(imported.manifest['sources']), 3)
        self.assertEqual(len(imported.manifest['assets']), 1)
        exported = export_workspace(imported.root, self.root / 'unchanged', self.registry, self.formats, reserve_bytes=0)
        self.assertEqual({item['name'] for item in exported.manifest['sources']}, set(self.raw))
        for name, raw in self.raw.items():
            self.assertEqual((exported.root / name).read_bytes(), raw)
        path = imported.manifest['assets'][0]['document_path']
        replacement = b'[{"speaker":"Player","text":"Longer localized dialogue","command":7}]'
        changed = export_workspace(imported.root, self.root / 'changed', self.registry, self.formats,
                                   document_replacements={path: replacement}, reserve_bytes=0)
        with_files = {name: io.BytesIO((changed.root / name).read_bytes()) for name in self.raw}
        index = self.registry.inspect_package(self.codec.codec_id, with_files, context=self.native_context)
        output = io.BytesIO()
        self.registry.read_package_member(self.codec.codec_id, with_files, index, '0', output, context=self.native_context)
        self.assertEqual(output.getvalue(), replacement)
        self.assertTrue((changed.root / 'payload.bin').read_bytes().endswith(b'unchanged'))

    def test_bad_cross_file_rebuild_publishes_no_partial_outputs(self):
        imported = create_workspace(self.streams(), self.profile, self.root / 'work', self.registry, self.formats, reserve_bytes=0, context=self.native_context)
        path = imported.manifest['assets'][0]['document_path']
        self.codec.broken = True
        destination = self.root / 'failed'
        with self.assertRaises(GameAssetError):
            export_workspace(imported.root, destination, self.registry, self.formats,
                             document_replacements={path: b'[{"speaker":"Player","text":"Changed","command":7}]'}, reserve_bytes=0)
        self.assertFalse(destination.exists())
        self.assertEqual(set(self.root.iterdir()), {imported.root})

    def test_rebuild_requires_distinct_streams_and_complete_outputs(self):
        streams = self.streams()
        index = self.registry.inspect_package(self.codec.codec_id, streams, context=self.native_context)
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, streams, index, {}, {'index.bin': io.BytesIO()}, context=self.native_context)
        with self.assertRaises(GameAssetError):
            self.registry.rebuild_package(self.codec.codec_id, streams, index, {}, streams, context=self.native_context)

    def test_truncate_admits_aggregate_output_before_touching_the_next_file(self):
        streams = self.streams()
        index = self.registry.inspect_package(self.codec.codec_id, streams, context=self.native_context)
        streams = {'index.bin': io.BytesIO(b'a'), 'payload.bin': io.BytesIO(b'b')}
        def sparse_rebuild(sources, inspected, replacements, outputs, config, *, context):
            for output in outputs.values():
                output.truncate(24)
        with ExitStack() as stack:
            outputs = {name: stack.enter_context(tempfile.TemporaryFile()) for name in streams}
            with patch.object(self.codec, 'rebuild', side_effect=sparse_rebuild), \
                    patch('scriptneko.game_assets.registry.MAX_ARCHIVE_BYTES', 32), \
                    self.assertRaises(GameAssetError) as caught:
                self.registry.rebuild_package(self.codec.codec_id, streams, index, {}, outputs, context=self.native_context)
            self.assertEqual(caught.exception.code, 'limit')
            # Two individually legal 24-byte files exceed the 32-byte group.
            # The second file must not be extended before the rejection.
            self.assertEqual([output.seek(0, 2) for output in outputs.values()], [24, 0])

    def test_package_input_map_is_immutable_and_native_streams_are_read_only(self):
        streams = self.streams()
        original = self.codec.inspect
        observed = []
        def inspect(sources, config, *, context):
            with self.assertRaises(TypeError):
                sources['payload.bin'] = io.BytesIO(b'replaced')
            for source in sources.values():
                self.assertTrue(source.readable())
                self.assertFalse(source.writable())
                self.assertFalse(hasattr(source, 'write'))
                self.assertFalse(hasattr(source, 'name'))
                self.assertFalse(hasattr(source, 'fileno'))
            observed.append(True)
            return original(sources, config, context=context)
        with patch.object(self.codec, 'inspect', side_effect=inspect):
            index = self.registry.inspect_package(self.codec.codec_id, streams, context=self.native_context)
        self.assertEqual(observed, [True])
        with patch.object(self.codec, 'read_member') as read:
            with self.assertRaises(GameAssetError) as caught:
                self.registry.read_package_member(self.codec.codec_id, streams, index, '0', streams['payload.bin'], context=self.native_context)
            self.assertEqual(caught.exception.code, 'stream')
            read.assert_not_called()

    def test_aliased_or_case_colliding_inputs_are_rejected_before_codec_invocation(self):
        shared = io.BytesIO(b'x')
        for sources in ({'index.bin': shared, 'payload.bin': shared},
                        {'index.bin': io.BytesIO(b'x'), 'INDEX.BIN': io.BytesIO(b'y')},
                        {'caf\u00e9.bin': io.BytesIO(b'x'), 'cafe\u0301.bin': io.BytesIO(b'y')}):
            with self.subTest(names=list(sources)), patch.object(self.codec, 'inspect') as inspect:
                with self.assertRaises(GameAssetError):
                    self.registry.inspect_package(self.codec.codec_id, sources, context=self.native_context)
                inspect.assert_not_called()

    def test_incomplete_package_blocks_preceding_independent_source_before_io(self):
        from scriptneko.sdk import GameSource, SingleFileArchiveCodec
        self.registry.register_archive_codec(SingleFileArchiveCodec('fixture:loose'))
        mixed = GameProfile('fixture:mixed', '1.0.0', 'Mixed', 'Engine', 'Edition', (
            GameSource('loose.bin', CodecRef('fixture:loose', '1.0.0', {'member_name': 'loose.bin'}),
                       (GameAssetRule('*', 'passthrough'),)), *self.profile.sources))
        class Unreadable:
            def read(self, *args):raise AssertionError('Incomplete package read native input')
            def seek(self, *args):raise AssertionError('Incomplete package sought native input')
            def tell(self):raise AssertionError('Incomplete package inspected native input')
        with self.assertRaises(GameAssetError) as caught:
            inspect_sources({'loose.bin': Unreadable(), 'index.bin': Unreadable()}, mixed,
                            self.registry, selected_sources=['loose.bin', 'index.bin'], context=self.native_context)
        self.assertEqual(caught.exception.code, 'package_incomplete')


class NativePackageHostTests(fixture.AppTestCase):
    setUp = native_fixture.NativeImportTests.setUp
    post = native_fixture.NativeImportTests.post
    ready = native_fixture.NativeImportTests.ready

    def test_group_flows_through_http_native_export_and_portable_project_restore(self):
        self.inputs = inputs()
        self.profile = profile(self.inputs)
        self.runtime.game_assets.register_package_codec(Package())
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values.update(profile_id=self.profile.profile_id, source_locale='ja', target_locale='de')
        incomplete = self.post({'index.bin': self.inputs['index.bin']})
        self.assertEqual(incomplete.status_code, 400, incomplete.json)
        self.assertEqual(incomplete.json['code'], 'package_incomplete')
        self.assertFalse(self.service._directory(self.operation).exists())
        self.assertEqual(self.post().status_code, 202)
        imported = self.ready()
        self.assertEqual(len(imported['inspection']['sources']), 3)
        project_id = imported['project']['id']

        def wait(read, state):
            deadline = monotonic() + 30
            while monotonic() < deadline:
                result = read()
                current = result.get('status', result.get('state'))
                if current == state:
                    return result
                if current in ('failed', 'cancelled'):
                    self.fail(str(result))
                sleep(.02)
            self.fail('Native package operation did not finish')

        def export_native(project):
            operation = uuid4().hex
            self.runtime.game_asset_exports.prepare(1, project, operation, include_images=True)
            exported = wait(lambda: self.runtime.game_asset_exports.status(1, operation), 'ready')
            self.assertEqual({item['name'] for item in exported['outputs']}, set(self.inputs))
            for name, raw in self.inputs.items():
                self.assertEqual(self.runtime.game_asset_exports.file(1, project, operation, name)[0].read_bytes(), raw)
        export_native(project_id)
        packages = self.runtime.project_packages
        operation = uuid4().hex
        packages.export(1, project_id, {'operation_id': operation})
        wait(lambda: packages.get(1, operation), 'completed')
        content = packages.content(1, operation)[0].read_bytes()
        restored = uuid4().hex
        packages.upload(1, {'operation_id': restored, 'filename': 'native-group.zip', 'size': len(content)})
        packages.part(1, restored, 0, content, sha256(content).hexdigest())
        packages.validate(1, restored)
        wait(lambda: packages.get(1, restored), 'preview')
        packages.apply(1, restored, {})
        target = wait(lambda: packages.get(1, restored), 'completed')['result']['project_id']
        response = self.client.get(f'/api/v1/projects/{target}/game-assets')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json['available'])
        self.assertEqual((response.json['source_locale'], response.json['target_locale']), ('ja', 'de'))
        project = self.runtime.projects.get(1, target)
        self.assertEqual((project['source_locale'], project['target_locale']), ('ja', 'de'))
        export_native(target)
