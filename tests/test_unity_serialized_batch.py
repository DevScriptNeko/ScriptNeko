"""Synthetic Unity batch equivalence and mutation-closure tests."""
from contextlib import contextmanager
from io import BytesIO
import unittest
from unittest.mock import patch

from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT
from plugins.vn_unity_container.plugin import setup
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.plugins import PluginCodec
from scriptneko.sdk import GameAssetError, PluginContext
from tests.test_rewrite_unity_serialized import fixture


class SerializedBatchTests(unittest.TestCase):
    def setUp(self):
        self.values = [('owned-%d' % n).encode() for n in range(90)]
        raw, _, _ = fixture([(n+1, 49, value) for n, value in enumerate(self.values)])
        self.source = BytesIO(raw)
        self.codec = SerializedArchiveCodec()
        self.cfg = {'variant': VARIANT, 'unity_version': '2018.4.9f1'}
        self.registry = GameAssetRegistry()
        self.registry.register_archive_codec(self.codec)
        self.index = self.registry.inspect(self.codec.codec_id, self.source, self.cfg, version=self.codec.version)

    def run_batch(self, keys, callback):
        self.registry.read_members(self.codec.codec_id, self.source, self.index, keys, callback,
                                   self.cfg, version=self.codec.version)

    def offset(self, n):
        return self.index.state.data_offset + self.index.members[n].state.relative_offset

    def test_batch_matches_singles_with_two_metadata_checks(self):
        received = []
        with patch.object(self.codec, 'checked', wraps=self.codec.checked) as checked:
            self.run_batch(tuple(m.key for m in reversed(self.index.members)),
                           lambda member, body: received.append(body))
            self.assertEqual(checked.call_count, 2)
        self.assertEqual(received, list(reversed(self.values)))

    def test_rejects_pending_or_previous_body_mutation(self):
        for mutate_later in (True, False):
            with self.subTest(mutate_later=mutate_later):
                self.setUp()
                keys = tuple(m.key for m in self.index.members[:2])
                def consumer(member, body):
                    if member.key == keys[0 if mutate_later else 1]:
                        self.source.seek(self.offset(1 if mutate_later else 0))
                        self.source.write(b'X')
                with self.assertRaises(GameAssetError): self.run_batch(keys, consumer)

    def test_rejects_native_metadata_or_public_index_mutation(self):
        for native in (True, False):
            with self.subTest(native=native):
                self.setUp()
                def consumer(member, body):
                    if native:
                        self.source.seek(0); self.source.write(b'X')
                    else:
                        object.__setattr__(self.index.members[-1].state, 'relative_offset', 0)
                with self.assertRaises(GameAssetError): self.run_batch((self.index.members[0].key,), consumer)

    def test_rejects_unknown_and_duplicate_keys_before_callback(self):
        received = []
        key = self.index.members[0].key
        for keys in (('unknown',), (key, key)):
            with self.subTest(keys=keys), self.assertRaises(GameAssetError):
                self.run_batch(keys, lambda member, body: received.append(body))
        self.assertEqual(received, [])

    def test_mutation_during_output_is_detected(self):
        source, offset = self.source, self.offset(0)
        class MutatingOutput(BytesIO):
            def write(self, data):
                source.seek(offset)
                source.write(b'X')
                return super().write(data)
        @contextmanager
        def output(key):
            yield MutatingOutput()
        with self.assertRaises(GameAssetError):
            self.codec.read_members(self.source, self.index, (self.index.members[0].key,), output, self.cfg)

    def test_preserves_primary_callback_exception(self):
        @contextmanager
        def output(key):
            raise RuntimeError('owned callback failure')
            yield BytesIO()
        with self.assertRaisesRegex(RuntimeError, 'owned callback failure'):
            self.codec.read_members(self.source, self.index, (self.index.members[0].key,), output, self.cfg)

    def test_lazy_plugin_bridge(self):
        context = PluginContext('vn_unity_container'); setup(context)
        class Manager:
            @contextmanager
            def operation(self, plugin_id, *, invocation):
                if plugin_id != 'vn_unity_container': raise AssertionError('unexpected plugin')
                yield context
        registry = GameAssetRegistry()
        registry.register_archive_codec(PluginCodec(Manager(), 'vn_unity_container', self.codec.codec_id, 'archive'))
        index = registry.inspect(self.codec.codec_id, self.source, self.cfg, version=self.codec.version)
        bodies = []
        registry.read_members(self.codec.codec_id, self.source, index, tuple(m.key for m in index.members),
                              lambda member, body: bodies.append(body), self.cfg, version=self.codec.version)
        self.assertEqual(bodies, self.values)


if __name__ == '__main__': unittest.main()
