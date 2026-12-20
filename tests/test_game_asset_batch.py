# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic source transactions and adversarial synchronous lifecycle cases."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
import threading
from types import MappingProxyType
import unittest
from unittest.mock import patch

from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import ArchiveIndex, ArchiveMember, GameAssetError

from scriptneko.game_assets import batch as B


def pack(values):
    raw = bytearray(b'BT01' + struct.pack('<I', len(values)))
    for key, name, body in values:
        key, name = key.encode(), name.encode()
        raw.extend(struct.pack('<HHI', len(key), len(name), len(body)))
        raw.extend(key); raw.extend(name); raw.extend(body)
    return bytes(raw)


def read_raw(source):
    source.seek(0, 2); size = source.tell(); source.seek(0)
    result = source.read(size)
    if type(result) is not bytes or len(result) != size:
        raise GameAssetError('source_changed', 'Owned source truncated')
    return result


def facts(index):
    return (index.codec_id, index.api_version, index.state,
        tuple((row.key, row.name, row.size, row.state) for row in index.members))


class OwnedCodec:
    api_version = 1
    codec_id = 'owned_batch:archive'
    version = '1.0.0'
    can_write = False

    def __init__(self):
        self.single_calls = self.batch_calls = self.full_reads = self.closures = 0
        self.outputs, self.factories = [], []

    def inspect(self, source, config):
        self.full_reads += 1
        raw = read_raw(source)
        if raw[:4] != b'BT01': raise GameAssetError('format', 'Owned header changed')
        count, position, members = struct.unpack_from('<I', raw, 4)[0], 8, []
        for _ in range(count):
            key_size, name_size, size = struct.unpack_from('<HHI', raw, position); position += 8
            key = raw[position:position + key_size].decode(); position += key_size
            name = raw[position:position + name_size].decode(); position += name_size
            body = raw[position:position + size]
            if len(body) != size: raise GameAssetError('source_changed', 'Owned body truncated')
            members.append(ArchiveMember(key, name, size, state=(position, sha256(body).hexdigest())))
            position += size
        if position != len(raw): raise GameAssetError('format', 'Owned extra bytes')
        return ArchiveIndex(self.codec_id, tuple(members), state=('owned-v1', sha256(raw).hexdigest(), len(raw)))

    def close(self, source, index, expected):
        self.closures += 1
        current = self.inspect(source, {})
        if facts(current) != expected or facts(index) != expected:
            raise GameAssetError('source_changed', 'Owned final source/index closure failed')

    def read_member(self, source, index, key, output, config):
        self.single_calls += 1
        current = self.inspect(source, config); expected = facts(current)
        if facts(index) != expected: raise GameAssetError('snapshot', 'Owned index changed')
        try:
            row = current.member(key)
            source.seek(row.state[0]); body = source.read(row.size)
            if len(body) != row.size or sha256(body).hexdigest() != row.state[1]:
                raise GameAssetError('source_changed', 'Owned body changed')
            for offset in range(0, len(body), 3): output.write(body[offset:offset + 3])
        finally:
            self.close(source, index, expected)

    def rebuild(self, *args):
        raise GameAssetError('read_only', 'Synthetic reader only')


class BatchCodec(OwnedCodec):
    batch_read_api_version = 1

    def read_members(self, source, index, keys, open_output, config):
        self.batch_calls += 1
        current = self.inspect(source, config); expected = facts(current)
        if facts(index) != expected: raise GameAssetError('snapshot', 'Owned index changed')
        # Complete prehash authority before any factory/consumer callback.
        captured = {}
        for key in keys:
            row = current.member(key); source.seek(row.state[0]); body = source.read(row.size)
            if len(body) != row.size or sha256(body).hexdigest() != row.state[1]:
                raise GameAssetError('source_changed', 'Owned prehash failed')
            captured[key] = (row.state[0], row.size, sha256(body).hexdigest())
        self.factories.append(open_output)
        try:
            for key in keys:
                offset, size, digest = captured[key]
                with open_output(key) as output:
                    self.outputs.append(output)
                    source.seek(offset); body = source.read(size)
                    if len(body) != size or sha256(body).hexdigest() != digest:
                        raise GameAssetError('source_changed', 'Owned output pass changed')
                    for start in range(0, len(body), 3): output.write(body[start:start + 3])
        finally:
            self.close(source, index, expected)


class ScriptCodec(BatchCodec):
    def __init__(self, script):
        super().__init__(); self.script = script

    def read_members(self, source, index, keys, open_output, config):
        return self.script(source, index, keys, open_output, config)


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.values = [('a', 'owned/a.bin', b'first'), ('b', 'owned/b.bin', b'second data'), ('z', 'owned/z.bin', b'')]
        self.raw = pack(self.values)

    def case(self, codec=None, source=None):
        codec = codec or BatchCodec(); source = source or BytesIO(self.raw)
        registry = GameAssetRegistry(); registry.register_archive_codec(codec)
        index = registry.inspect(codec.codec_id, source)
        codec.full_reads = 0
        return registry, codec, source, index

    def call(self, case, keys=('a', 'b', 'z'), consumer=None, before=None, config=None):
        registry, codec, source, index = case
        return registry.read_members(codec.codec_id, source, index, keys,
            consumer or (lambda member, raw: None), config, version='1.0.0', before_member=before)

    def test_valid_batch_actual_FileIO_sequence_and_immutable_consumer_bytes(self):
        with tempfile.TemporaryDirectory(prefix='owned-batch-fileio-') as folder:
            path = Path(folder) / 'owned.bin'; path.write_bytes(self.raw)
            with path.open('rb', buffering=0) as source:
                case = self.case(source=source); events = []
                def before(member): events.append(('before', member.key, member.size))
                def consume(member, raw):
                    self.assertIs(type(raw), bytes); self.assertIsNone(member.state)
                    events.append(('consume', member.key, len(raw)))
                self.call(case, before=before, consumer=consume)
                self.assertEqual(events, [('before', key, len(body)) if event == 0 else ('consume', key, len(body))
                    for key, _, body in self.values for event in range(2)])
                self.assertEqual((case[1].batch_calls, case[1].single_calls, case[1].closures), (1, 0, 1))
                self.assertEqual(case[1].full_reads, 2)
                self.assertEqual(path.read_bytes(), self.raw)

    def test_absent_capability_uses_actual_public_per_member_fallback(self):
        case = self.case(OwnedCodec()); received = []
        self.call(case, consumer=lambda member, raw: received.append((member.key, raw)))
        self.assertEqual(received, [(key, body) for key, _, body in self.values])
        self.assertEqual((case[1].single_calls, case[1].batch_calls, case[1].closures), (3, 0, 3))

    def test_optional_API_is_exact_and_invalid_optin_never_falls_back(self):
        for value in (False, True, 0, 2, '1'):
            codec = BatchCodec(); codec.batch_read_api_version = value
            with self.subTest(value=value), self.assertRaises(GameAssetError): self.case(codec)
            self.assertEqual(codec.single_calls, 0)

    def test_unknown_duplicate_malformed_and_excess_key_inputs_refuse_before_read(self):
        for keys in (('x',), ('a', 'a'), (True,), iter(('a',)), 'a'):
            case = self.case()
            with self.subTest(keys=type(keys)), self.assertRaises(GameAssetError): self.call(case, keys)
            self.assertEqual(case[1].batch_calls, 0)
        case = self.case(); self.call(case, ())
        self.assertEqual(case[1].batch_calls, 0)

    def test_capacity_failure_happens_before_BytesIO_allocation_or_output(self):
        case = self.case()
        def before(member): raise MemoryError('Owned capacity refusal')
        with patch.object(B, 'BytesIO', side_effect=AssertionError('Buffer must not be allocated')):
            with self.assertRaises(MemoryError): self.call(case, before=before)
        self.assertEqual(case[1].outputs, [])
        self.assertEqual(case[1].closures, 1)

    def test_consumers_are_provisional_until_late_full_source_closure(self):
        source = BytesIO(self.raw); case = self.case(source=source)
        staging, published = [], []
        def consume(member, raw):
            staging.append((member.key, raw))
            if member.key == 'b':
                position = case[3].member('a').state[0]
                source.seek(position); source.write(b'WRONG')
        with self.assertRaises(GameAssetError):
            self.call(case, consumer=consume)
            published.extend(staging)
        self.assertTrue(staging); self.assertFalse(published)
        self.assertEqual(case[1].closures, 1)

    def test_before_first_output_cannot_change_a_later_prehash_body(self):
        source = BytesIO(self.raw); case = self.case(source=source)
        def before(member):
            if member.key == 'a':
                source.seek(case[3].member('b').state[0]); source.write(b'X')
        with self.assertRaises(GameAssetError): self.call(case, before=before)
        self.assertEqual(case[1].closures, 1)

    def test_index_mutation_and_lookup_forgery_are_rejected(self):
        mutations = [lambda index: object.__setattr__(index.members[0], 'size', True),
            lambda index: object.__setattr__(index, 'api_version', True),
            lambda index: object.__setattr__(index, '_members_by_key', MappingProxyType({'a': index.members[1]})),
            lambda index: object.__delattr__(index, 'api_version')]
        for mutate in mutations:
            case = self.case(); mutate(case[3])
            with self.assertRaises(GameAssetError): self.call(case)
        case = self.case()
        def consume(member, raw): object.__setattr__(case[3].members[-1], 'name', 'changed.bin')
        with self.assertRaises(GameAssetError): self.call(case, consumer=consume)

    def test_mapping_hidden_behind_proxy_has_bounded_complete_lookup_iteration(self):
        case = self.case()
        class Endless(dict):
            iterations = 0
            def __iter__(self):
                while True:
                    self.iterations += 1
                    yield 'a'
        lookup = Endless(a=case[3].members[0])
        object.__setattr__(case[3], '_members_by_key', MappingProxyType(lookup))
        with self.assertRaises(GameAssetError): self.call(case)
        self.assertLessEqual(lookup.iterations, 2)

    def test_missing_incomplete_pending_and_escaped_contexts_refuse(self):
        def nothing(*args): return None
        def pending(source, index, keys, factory, config): factory(keys[0])
        def open_only(source, index, keys, factory, config):
            context = factory(keys[0]); self.saved_context = context
            self.saved_writer = context.__enter__()
        for script in (nothing, pending, open_only):
            case = self.case(ScriptCodec(script))
            with self.subTest(script=script.__name__), self.assertRaises(GameAssetError): self.call(case)
        self.assertTrue(self.saved_writer.closed)
        with self.assertRaises(GameAssetError): self.saved_writer.write(b'x')
        with self.assertRaises(GameAssetError): self.saved_context.__exit__(None, None, None)

    def test_nested_outoforder_duplicate_and_reused_contexts_are_sticky(self):
        def nested(source, index, keys, factory, config):
            with factory(keys[0]): factory(keys[1])
        def wrong(source, index, keys, factory, config): factory(keys[1])
        def duplicate(source, index, keys, factory, config):
            with factory(keys[0]) as output: output.write(b'first')
            factory(keys[0])
        def reused(source, index, keys, factory, config):
            context = factory(keys[0])
            with context as output: output.write(b'first')
            context.__enter__()
        for script in (nested, wrong, duplicate, reused):
            with self.subTest(script=script.__name__), self.assertRaises(GameAssetError): self.call(self.case(ScriptCodec(script)))

    def test_caught_factory_violation_cannot_be_reported_as_success(self):
        def script(source, index, keys, factory, config):
            try: factory('unknown')
            except GameAssetError: pass
            return None
        with self.assertRaises(GameAssetError): self.call(self.case(ScriptCodec(script)))

    def test_short_and_excess_output_and_provider_nonNone_refuse(self):
        def short(source, index, keys, factory, config):
            with factory(keys[0]) as output: output.write(b'bad')
        def excess(source, index, keys, factory, config):
            with factory(keys[0]) as output: output.write(b'too many')
        def result(*args): return 1
        for script in (short, excess, result):
            with self.subTest(script=script.__name__), self.assertRaises(GameAssetError): self.call(self.case(ScriptCodec(script)))

    def test_retained_writers_and_factory_are_revoked_after_success(self):
        case = self.case(); self.call(case)
        for writer in case[1].outputs:
            self.assertTrue(writer.closed)
            for action in (lambda: writer.write(b'x'), lambda: writer.seek(0), writer.tell,
                           writer.truncate, writer.flush, writer.writable, writer.seekable):
                with self.assertRaises(GameAssetError): action()
        with self.assertRaises(GameAssetError): case[1].factories[0]('a')

    def test_consumer_and_capacity_return_values_and_async_callbacks_refuse(self):
        async def asynchronous(*args): return None
        def generator(*args): yield b'not synchronous'
        for consumer in (lambda *args: True, asynchronous, generator):
            with self.assertRaises(GameAssetError): self.call(self.case(), consumer=consumer)
        for before in (lambda *args: True, asynchronous, generator):
            with self.assertRaises(GameAssetError): self.call(self.case(), before=before)
        def returns_generator(*args): return (item for item in ())
        with self.assertRaises(GameAssetError): self.call(self.case(), consumer=returns_generator)

    def test_async_generator_and_coroutine_provider_are_not_executed_or_fallback(self):
        async def asynchronous(*args): return None
        def generator(*args): yield None
        for script in (asynchronous, generator):
            case = self.case(ScriptCodec(script))
            with self.assertRaises(GameAssetError): self.call(case)
            self.assertEqual(case[1].single_calls, 0)

    def test_callback_member_description_cannot_hide_mutation_with_equal_None(self):
        class EqualNone:
            def __eq__(self, other): return other is None
        def before(member): object.__setattr__(member, 'state', EqualNone())
        with self.assertRaises(GameAssetError): self.call(self.case(), before=before)
        def consume(member, raw): object.__setattr__(member, 'size', True)
        with self.assertRaises(GameAssetError): self.call(self.case(), consumer=consume)

    def test_reentrant_same_source_and_factory_cross_thread_are_refused(self):
        case = self.case()
        def consume(member, raw): self.call(case, ('z',))
        with self.assertRaises(GameAssetError): self.call(case, consumer=consume)
        def script(source, index, keys, factory, config):
            errors = []
            def worker():
                try: factory(keys[0])
                except BaseException as error: errors.append(error)
            thread = threading.Thread(target=worker); thread.start(); thread.join()
            self.assertEqual(len(errors), 1); self.assertIsInstance(errors[0], GameAssetError)
        with self.assertRaises(GameAssetError): self.call(self.case(ScriptCodec(script)))

    def test_consumer_resource_error_and_cancellation_leave_no_successful_transaction(self):
        case = self.case()
        def consume(member, raw): raise MemoryError('Owned consumer resource failure')
        with self.assertRaises(MemoryError): self.call(case, consumer=consume)
        self.assertEqual(case[1].closures, 1)
        case = self.case()
        with patch.object(B, '_cancel', side_effect=GameAssetError('cancelled', 'Owned cancelled')):
            with self.assertRaises(GameAssetError): self.call(case)

    def test_full_graph_capture_count_is_constant_not_per_member(self):
        values = [(f'key-{number}', f'owned/{number}.bin', b'x') for number in range(1000)]
        case = self.case(source=BytesIO(pack(values)))
        with patch.object(B, 'index_capture', wraps=B.index_capture) as capture:
            self.call(case, tuple(row[0] for row in values))
        self.assertLessEqual(capture.call_count, 5)
        self.assertEqual(case[1].batch_calls, 1)

    def test_provider_mutating_captured_config_is_rejected_once_at_final_boundary(self):
        for mutate in (lambda config: config.update(extra=True), lambda config: config.update(number=True)):
            def script(source, index, keys, factory, config):
                for key, _, body in self.values:
                    with factory(key) as output: output.write(body)
                mutate(config)
            with self.subTest(mutation=mutate), self.assertRaises(GameAssetError):
                self.call(self.case(ScriptCodec(script)), config={'number': 1})

    def test_provider_inserted_callback_bearing_config_is_rejected_without_invoking_it(self):
        class ForeignMapping(dict):
            iterations = 0
            def __iter__(self):
                self.iterations += 1
                return super().__iter__()
            def items(self):
                self.iterations += 1
                return super().items()
        foreign = ForeignMapping(owned=True)
        def script(source, index, keys, factory, config):
            for key, _, body in self.values:
                with factory(key) as output: output.write(body)
            config['foreign'] = foreign
        with self.assertRaises(GameAssetError): self.call(self.case(ScriptCodec(script)))
        self.assertEqual(foreign.iterations, 0)


if __name__ == '__main__': unittest.main()
