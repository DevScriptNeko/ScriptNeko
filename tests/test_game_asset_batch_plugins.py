# SPDX-License-Identifier: GPL-3.0-only
"""Portable optional archive batch metadata and real plugin lifecycle proofs."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from plugin_manager import PluginManager
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.registry import validate_codec
from scriptneko.sdk import (ARCHIVE_BATCH_API_VERSION, ArchiveBatchCodec, ArchiveIndex,
    ArchiveMember, GameAssetError, Invocation, SDK_VERSION)
from scriptneko.sdk._scope import current, invocation_scope

PLUGIN = '''from scriptneko.sdk import ArchiveIndex, ArchiveMember
class Codec:
    api_version=1
    codec_id='batch_fixture:archive'
    version='1.0.0'
    can_write=False
    batch_read_api_version=1
    def __init__(self): self.events=[]
    def inspect(self,source,config):
        source.seek(0,2)
        return ArchiveIndex(self.codec_id,(ArchiveMember('one','owned.bin',source.tell()),))
    def read_member(self,source,index,key,output,config):
        self.events.append('single')
        source.seek(0); output.write(source.read(index.member(key).size))
    def read_members(self,source,index,keys,open_output,config):
        self.events.append('batch-start')
        for key in keys:
            with open_output(key) as output:
                source.seek(0); output.write(source.read(index.member(key).size))
        self.events.append('batch-end')
    def rebuild(self,*args): raise RuntimeError('Owned read-only fixture')
def setup(context):
    codec=Codec()
    context.register_archive_codec(codec)
    context.on_start(lambda:codec.events.append('startup'))
    context.on_shutdown(lambda:codec.events.append('shutdown'))
'''


class BatchPluginTests(unittest.TestCase):
    def manager(self, *, enabled=True, minimum='2.23.0'):
        temporary = tempfile.TemporaryDirectory(prefix='owned-batch-plugin-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name); folder = root / 'plugins/batch_fixture'; folder.mkdir(parents=True)
        manifest = {'id': 'batch_fixture', 'name': 'Owned batch fixture', 'version': '1.0.0',
            'api_version': 2, 'min_sdk': minimum, 'enabled_by_default': enabled,
            'capabilities': ['archive_codecs'], 'archive_codecs': ['batch_fixture:archive']}
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (folder / 'plugin.py').write_text(PLUGIN, encoding='utf-8')
        # Writable installed packages deliberately ignore manifest auto-enable;
        # this owned fixture models the explicit administrator choice.
        config = {'PLUGINS': {'batch_fixture': {'enabled': enabled}}}
        manager = PluginManager(root / 'plugins', lambda: config, data_root=root / 'state')
        self.addCleanup(manager.shutdown)
        registry = GameAssetRegistry(); manager.register_game_assets(registry)
        return manager, registry, config

    def test_new_public_protocol_constant_and_SDK_leave_old_API_numbers_unchanged(self):
        from scriptneko.sdk import GAME_ASSET_API_VERSION, PACKAGE_CODEC_API_VERSION
        self.assertEqual(SDK_VERSION, '2.27.0')
        self.assertEqual(ARCHIVE_BATCH_API_VERSION, 1)
        self.assertEqual((GAME_ASSET_API_VERSION, PACKAGE_CODEC_API_VERSION), (1, 2))
        self.assertTrue(getattr(ArchiveBatchCodec, '_is_protocol', False))

    def test_discovery_and_disabled_lazy_batch_access_do_not_load_plugin(self):
        manager, registry, _ = self.manager(enabled=False)
        self.assertIsNone(manager.records['batch_fixture']['context'])
        index = ArchiveIndex('batch_fixture:archive', (ArchiveMember('one', 'owned.bin', 5),))
        with self.assertRaises(GameAssetError):
            registry.read_members('batch_fixture:archive', BytesIO(b'owned'), index, ('one',),
                lambda member, raw: None, version='1.0.0')
        self.assertIsNone(manager.records['batch_fixture']['context'])
        self.assertEqual(manager.records['batch_fixture']['active_calls'], 0)

    def test_one_lifecycle_operation_and_invocation_cover_capacity_and_consumer_callbacks(self):
        manager, registry, config = self.manager()
        source = BytesIO(b'owned')
        index = registry.inspect('batch_fixture:archive', source, version='1.0.0')
        context = manager.records['batch_fixture']['context']
        codec = context.archive_codecs['batch_fixture:archive']
        observations = []
        def observe(phase):
            scope = current.get()
            observations.append((phase, manager.records['batch_fixture']['active_calls'],
                scope.project_id, scope.actor_id, scope.request_id, scope.surface, scope.readonly))
        def before(member): observe('before')
        def consumer(member, raw):
            self.assertEqual((member.key, member.name, member.state, raw), ('one', 'owned.bin', None, b'owned'))
            observe('consumer')
        with invocation_scope(Invocation(project_id='owned-project', actor_id=7,
                request_id='owned-request', surface='owned-test', readonly=False)):
            registry.read_members('batch_fixture:archive', source, index, ('one',), consumer,
                version='1.0.0', before_member=before)
        self.assertEqual(observations, [(phase, 1, 'owned-project', 7, 'owned-request', 'game_asset', True)
                                      for phase in ('before', 'consumer')])
        self.assertEqual(codec.events, ['startup', 'batch-start', 'batch-end'])
        self.assertEqual(manager.records['batch_fixture']['active_calls'], 0)
        config['PLUGINS'] = {'batch_fixture': {'enabled': False}}
        with self.assertRaises(GameAssetError):
            registry.read_members('batch_fixture:archive', source, index, ('one',), consumer, version='1.0.0')

    def test_shutdown_during_capacity_callback_cancels_batch_and_defers_cleanup_until_exit(self):
        manager, registry, _ = self.manager()
        source = BytesIO(b'owned'); index = registry.inspect('batch_fixture:archive', source)
        codec = manager.records['batch_fixture']['context'].archive_codecs['batch_fixture:archive']
        consumers = []
        def before(member):
            self.assertEqual(manager.records['batch_fixture']['active_calls'], 1)
            failures = manager.shutdown('batch_fixture')
            self.assertTrue(failures)
            self.assertNotIn('shutdown', codec.events)
        with self.assertRaises(GameAssetError):
            registry.read_members('batch_fixture:archive', source, index, ('one',),
                lambda member, raw: consumers.append(raw), before_member=before)
        self.assertEqual(consumers, [])
        self.assertEqual(manager.records['batch_fixture']['active_calls'], 0)
        self.assertEqual(codec.events[-1], 'shutdown')
        self.assertNotIn('batch-end', codec.events)

    def test_literal_optional_metadata_can_keep_compatible_older_manifest_minimum(self):
        manager, registry, _ = self.manager(minimum='2.22.0')
        source = BytesIO(b'owned'); index = registry.inspect('batch_fixture:archive', source)
        values = []
        registry.read_members('batch_fixture:archive', source, index, ('one',),
            lambda member, raw: values.append(raw))
        self.assertEqual(values, [b'owned'])
        self.assertIsNotNone(manager.records['batch_fixture']['context'])

    def test_opted_in_signature_and_async_methods_are_validated_at_registration(self):
        class Base:
            api_version, codec_id, version, can_write, batch_read_api_version = 1, 'owned:batch', '1.0.0', False, 1
            def inspect(self, source, config): return ArchiveIndex(self.codec_id, ())
            def read_member(self, source, index, key, output, config): return None
            def rebuild(self, source, index, replacements, output, config): return None
        def keyword_config(self, source, index, keys, output, *, config): pass
        def missing_argument(self, source, index, keys, output): pass
        async def asynchronous(self, source, index, keys, output, config): pass
        def generator(self, source, index, keys, output, config): yield None
        for method in (keyword_config, missing_argument, asynchronous, generator):
            cls = type('InvalidOwnedBatch', (Base,), {'read_members': method})
            with self.subTest(method=method.__name__), self.assertRaises(GameAssetError):
                validate_codec(cls(), 'archive')


if __name__ == '__main__': unittest.main()
