# SPDX-License-Identifier: GPL-3.0-only
"""Owned ordinary files and callback fixtures; no installed games are read."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import random
from pathlib import Path
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_kirikiri.archive import CHUNK, XP3ArchiveCodec
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError, GameAssetError
from test_rewrite_xp3 import fixture


CONFIG = {'variant': 'standard-unprotected-v1'}
TEXT_CONFIG = {'variant': 'kag-text-v1', 'encoding': 'utf-8'}


class XP3GuardRegressions(unittest.TestCase):
    def test_replacement_keys_and_count_are_bounded_before_output(self):
        raw = fixture([('owned/a.bin', [(0, b'A')]), ('owned/b.bin', [(0, b'B')])])
        for key in (None, True, 'x' * 100000, 'member-00000x'):
            codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
            index = codec.inspect(source, CONFIG)
            with self.subTest(key_type=type(key).__name__), self.assertRaises(GameAssetError) as raised:
                codec.rebuild(source, index, {key: BytesIO(b'Owned')}, output, CONFIG)
            self.assertEqual(raised.exception.code, 'unknown_member')
            self.assertEqual(output.getvalue(), b'')
        codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        key = index.members[0].key

        class DuplicateMapping(Mapping):
            def __iter__(self):
                return iter((key, key))

            def __len__(self):
                return 2

            def __getitem__(self, name):
                return BytesIO(b'Owned')

        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(source, index, DuplicateMapping(), output, CONFIG)
        self.assertEqual(raised.exception.code, 'limit')
        self.assertEqual(output.getvalue(), b'')

    def test_replacement_mapping_is_captured_once_without_second_alias_substitution(self):
        raw = fixture()
        codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        key = index.members[0].key
        accesses = []

        class SubstitutingMap(Mapping):
            def __iter__(self):
                return iter((key,))

            def __len__(self):
                return 1

            def __getitem__(self, name):
                accesses.append(name)
                return BytesIO(b'Owned replacement') if len(accesses) == 1 else source

        codec.rebuild(source, index, SubstitutingMap(), output, CONFIG)
        self.assertEqual(accesses, [key])
        rebuilt = BytesIO(output.getvalue())
        again = codec.inspect(rebuilt, CONFIG)
        member = BytesIO()
        codec.read_member(rebuilt, again, again.members[0].key, member, CONFIG)
        self.assertEqual(member.getvalue(), b'Owned replacement')
        self.assertEqual(source.getvalue(), raw)

    def test_mapping_callbacks_cannot_change_original_index_or_variant_before_output(self):
        raw = fixture()
        for mutation in ('lookup', 'config'):
            codec, source, output, config = XP3ArchiveCodec(), BytesIO(raw), BytesIO(), dict(CONFIG)
            index = codec.inspect(source, config)
            key = index.members[0].key

            class MutatingMap(Mapping):
                def __iter__(self):
                    if mutation == 'lookup':
                        object.__setattr__(index, '_members_by_key', MappingProxyType({}))
                    else:
                        config['variant'] = 'unqualified-owned-variant'
                    return iter((key,))

                def __len__(self):
                    return 1

                def __getitem__(self, name):
                    return BytesIO(b'Owned changed bytes')

            with self.subTest(mutation=mutation), self.assertRaises(GameAssetError):
                codec.rebuild(source, index, MutatingMap(), output, config)
            self.assertEqual(output.getvalue(), b'')
            self.assertEqual(source.getvalue(), raw)

    def test_outputs_must_be_empty_and_at_zero_before_read_or_rebuild(self):
        raw = fixture()
        for operation in ('read', 'rebuild'):
            for existing in (b'Owned existing output', b''):
                codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO(existing)
                output.seek(1)
                index = codec.inspect(source, CONFIG)
                with self.subTest(operation=operation, existing=bool(existing)), self.assertRaises(GameAssetError) as raised:
                    if operation == 'read':
                        codec.read_member(source, index, index.members[0].key, output, CONFIG)
                    else:
                        codec.rebuild(source, index, {}, output, CONFIG)
                self.assertEqual(raised.exception.code, 'stream')
                self.assertEqual(output.getvalue(), existing)
                self.assertEqual(source.getvalue(), raw)

    def test_output_write_callback_cannot_rewind_its_position(self):
        raw = fixture()
        for operation in ('read', 'rebuild'):
            codec, source = XP3ArchiveCodec(), BytesIO(raw)
            index = codec.inspect(source, CONFIG)

            class RewindingOutput(BytesIO):
                def write(self, block):
                    count = super().write(block)
                    self.seek(0)
                    return count

            with self.subTest(operation=operation), self.assertRaises(GameAssetError) as raised:
                if operation == 'read':
                    codec.read_member(source, index, index.members[0].key, RewindingOutput(), CONFIG)
                else:
                    codec.rebuild(source, index, {}, RewindingOutput(), CONFIG)
            self.assertEqual(raised.exception.code, 'stream')
            self.assertEqual(source.getvalue(), raw)

    def test_equal_adler_replacement_mutation_cannot_pass_changed_or_equal_rebuild(self):
        first, collision = b'@@@', b'A>A'
        self.assertNotEqual(first, collision)
        self.assertEqual(zlib.adler32(first), zlib.adler32(collision))
        for initially_equal in (False, True):
            raw = fixture([('owned/collision.bin', [(0, first if initially_equal else b'Original owned bytes')])])
            codec, source, replacement = XP3ArchiveCodec(), BytesIO(raw), BytesIO(first)
            index = codec.inspect(source, CONFIG)

            class SwitchingOutput(BytesIO):
                def write(self, block):
                    replacement.seek(0)
                    replacement.write(collision)
                    replacement.seek(0)
                    return super().write(block)

            with self.subTest(initially_equal=initially_equal), self.assertRaises(GameAssetError) as raised:
                codec.rebuild(source, index, {index.members[0].key: replacement}, SwitchingOutput(), CONFIG)
            self.assertEqual(raised.exception.code, 'conflict')
            self.assertEqual(source.getvalue(), raw)

    def test_stream_alias_probe_preserves_an_explicit_cancellation(self):
        raw = fixture()
        codec = XP3ArchiveCodec()

        class RefusingOutput(BytesIO):
            def fileno(self):
                raise GameAssetError('cancelled', 'Owned cancellation during descriptor inspection')

        with tempfile.TemporaryFile('w+b') as source:
            source.write(raw)
            source.seek(0)
            index = codec.inspect(source, CONFIG)
            output = RefusingOutput()
            with self.assertRaises(GameAssetError) as raised:
                codec.read_member(source, index, index.members[0].key, output, CONFIG)
            self.assertEqual(raised.exception.code, 'cancelled')
            self.assertEqual(output.getvalue(), b'')
            source.seek(0)
            self.assertEqual(source.read(), raw)

    def test_derived_lookup_corruption_is_rejected_before_read_or_rebuild_output(self):
        raw = fixture([('owned/a.bin', [(0, b'OWNED A')]), ('owned/b.bin', [(0, b'OWNED B')])])
        for operation in ('read', 'rebuild'):
            with self.subTest(operation=operation):
                codec, source, output = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
                index = codec.inspect(source, CONFIG)
                a, b = index.members
                object.__setattr__(index, '_members_by_key', MappingProxyType({a.key: b, b.key: b}))
                with self.assertRaises(GameAssetError) as raised:
                    if operation == 'read':
                        codec.read_member(source, index, a.key, output, CONFIG)
                    else:
                        codec.rebuild(source, index, {a.key: BytesIO(b'Changed owned A')}, output, CONFIG)
                self.assertEqual(raised.exception.code, 'index')
                self.assertEqual(output.getvalue(), b'')
                self.assertEqual(source.getvalue(), raw)

    def test_separate_handles_to_same_file_are_rejected_without_any_original_write(self):
        raw = fixture()
        with tempfile.TemporaryDirectory(prefix='owned-xp3-alias-') as temporary:
            path = Path(temporary) / 'owned.xp3'
            path.write_bytes(raw)
            for operation in ('read', 'rebuild'):
                with self.subTest(operation=operation), path.open('rb') as source, path.open('r+b') as output:
                    codec = XP3ArchiveCodec()
                    index = codec.inspect(source, CONFIG)
                    with self.assertRaises(GameAssetError) as raised:
                        if operation == 'read':
                            codec.read_member(source, index, index.members[0].key, output, CONFIG)
                        else:
                            codec.rebuild(source, index, {}, output, CONFIG)
                    self.assertEqual(raised.exception.code, 'stream')
                self.assertEqual(sha256(path.read_bytes()).digest(), sha256(raw).digest())

    def test_replacement_aliases_to_source_or_output_are_refused_before_output(self):
        raw = fixture()
        with tempfile.TemporaryDirectory(prefix='owned-xp3-replacement-alias-') as temporary:
            source_path, output_path = Path(temporary) / 'source.xp3', Path(temporary) / 'output.xp3'
            source_path.write_bytes(raw)
            for alias in ('source', 'output'):
                output_path.write_bytes(b'Owned existing output')
                with self.subTest(alias=alias), source_path.open('rb') as source, output_path.open('r+b') as output:
                    codec = XP3ArchiveCodec()
                    index = codec.inspect(source, CONFIG)
                    with (source_path if alias == 'source' else output_path).open('rb') as replacement:
                        with self.assertRaises(GameAssetError) as raised:
                            codec.rebuild(source, index, {index.members[0].key: replacement}, output, CONFIG)
                    self.assertEqual(raised.exception.code, 'stream')
                self.assertEqual(source_path.read_bytes(), raw)
                self.assertEqual(output_path.read_bytes(), b'Owned existing output')

    def test_output_callback_cannot_redirect_raw_or_zlib_member_reads(self):
        payload = random.Random(68031).randbytes(3 * CHUNK + 17)
        raw = fixture([('owned/long.bin', [(0, payload), (1, payload)])])
        codec, source = XP3ArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)

        class SeekingOutput(BytesIO):
            def write(self, block):
                count = super().write(block)
                source.seek(0)
                return count

        output = SeekingOutput()
        codec.read_member(source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), payload * 2)
        self.assertEqual(source.getvalue(), raw)

    def test_output_callback_cannot_redirect_original_or_replacement_rebuild_reads(self):
        payload = random.Random(7924).randbytes(3 * CHUNK + 17)
        raw = fixture([('owned/long.bin', [(0, payload)])])
        codec = XP3ArchiveCodec()
        for changed in (False, True):
            source = BytesIO(raw)
            replacement = BytesIO(payload[::-1] if changed else payload)
            index = codec.inspect(source, CONFIG)

            class SeekingOutput(BytesIO):
                def write(self, block):
                    count = super().write(block)
                    source.seek(0)
                    replacement.seek(0)
                    return count

            with self.subTest(changed=changed):
                output = SeekingOutput()
                codec.rebuild(source, index, {index.members[0].key: replacement}, output, CONFIG)
                result = output.getvalue()
                if not changed:
                    self.assertEqual(result, raw)
                else:
                    self.assertEqual(result[19:len(raw)], raw[19:])
                    rebuilt = BytesIO(result)
                    again = codec.inspect(rebuilt, CONFIG)
                    member = BytesIO()
                    codec.read_member(rebuilt, again, again.members[0].key, member, CONFIG)
                    self.assertEqual(member.getvalue(), payload[::-1])
                self.assertEqual(source.getvalue(), raw)

    def test_output_callback_cannot_change_selected_member_through_public_lookup(self):
        raw = fixture([('owned/a.bin', [(0, b'OWNED A')]), ('owned/b.bin', [(0, b'OWNED B')])])
        codec, source = XP3ArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        a, b = index.members

        class MutatingOutput(BytesIO):
            def write(self, block):
                object.__setattr__(index, '_members_by_key', MappingProxyType({a.key: b, b.key: b}))
                return super().write(block)

        output = MutatingOutput()
        with self.assertRaises(GameAssetError) as raised:
            codec.read_member(source, index, a.key, output, CONFIG)
        self.assertEqual(raised.exception.code, 'index')
        self.assertEqual(output.getvalue(), b'OWNED A')
        self.assertEqual(source.getvalue(), raw)


class KAGGuardRegressions(unittest.TestCase):
    def test_configuration_duplicate_or_endless_keys_stop_after_bounded_iteration(self):
        codec, raw = KagScenario(), b'Owned text[p]\n'
        for keys in (('variant', 'variant'), ('variant', 'encoding', 'unknown')):
            reads, yielded = [], []

            class EndlessConfig(Mapping):
                def __iter__(self):
                    for key in keys:
                        yielded.append(key)
                        yield key
                    raise AssertionError('Configuration iteration was not bounded')

                def __len__(self):
                    raise AssertionError('Do not trust the caller mapping length')

                def __getitem__(self, key):
                    reads.append(key)
                    return TEXT_CONFIG[key]

            with self.subTest(keys=keys), self.assertRaises(FormatError) as raised:
                codec.parse(raw, EndlessConfig())
            self.assertEqual(raised.exception.diagnostic.code, 'config')
            self.assertLessEqual(len(yielded), 3)
            self.assertLessEqual(len(reads), 2)

    def test_duplicate_endless_targets_stop_before_a_second_value_lookup(self):
        codec, raw = KagScenario(), b'Owned text[p]\n'
        document = codec.parse(raw, TEXT_CONFIG)
        key, reads = document.units[0].key, []

        class EndlessTargets(Mapping):
            def __iter__(self):
                while True:
                    yield key

            def __len__(self):
                raise AssertionError('Do not trust the caller mapping length')

            def __getitem__(self, name):
                reads.append(name)
                if len(reads) > 1:
                    raise AssertionError('Duplicate target was looked up again')
                return 'Changed owned text'

        with self.assertRaises(FormatError) as raised:
            codec.render(document, EndlessTargets(), TEXT_CONFIG)
        self.assertEqual(raised.exception.diagnostic.code, 'limit')
        self.assertEqual(reads, [key])

    def test_changed_target_work_is_bounded_before_control_character_scans(self):
        codec = KagScenario()
        raw = b'A[r]B[r]C[p]\n'
        document = codec.parse(raw, TEXT_CONFIG)
        # All three values are individually small, but together exceed the
        # scaled budget. NUL would fail a later control scan with code 'text'.
        targets = {unit.key: '\0' + 'x' * 24 for unit in document.units}
        with patch('plugins.vn_kirikiri.scenario.MAX_BYTES', 64), self.assertRaises(FormatError) as raised:
            codec.render(document, targets, TEXT_CONFIG)
        self.assertEqual(raised.exception.diagnostic.code, 'limit')

    def test_later_span_deletion_can_offset_an_earlier_expansion_within_final_limit(self):
        codec = KagScenario()
        raw = b'A' * 70 + b'[r]' + b'B' * 70 + b'[p]\n'
        document = codec.parse(raw, TEXT_CONFIG)
        targets = {document.units[0].key: 'C' * 150, document.units[1].key: ''}
        with patch('plugins.vn_kirikiri.scenario.MAX_BYTES', 160):
            self.assertEqual(codec.render(document, targets, TEXT_CONFIG), b'C' * 150 + b'[r][p]\n')

    def test_config_callback_cannot_replace_document_before_original_bytes_are_captured(self):
        codec, raw = KagScenario(), b'Owned text[p]\n'
        document = codec.parse(raw, TEXT_CONFIG)
        forged = codec.parse(b'Forged owned text[p]\n', TEXT_CONFIG)

        class MutatingConfig(Mapping):
            def __iter__(self):
                for field in ('format_id', 'raw', 'units', 'state', 'diagnostics', 'api_version'):
                    object.__setattr__(document, field, getattr(forged, field))
                return iter(TEXT_CONFIG)

            def __len__(self):
                return len(TEXT_CONFIG)

            def __getitem__(self, key):
                return TEXT_CONFIG[key]

        with self.assertRaises(FormatError) as raised:
            codec.render(document, {}, MutatingConfig())
        self.assertEqual(raised.exception.diagnostic.code, 'snapshot')

    def test_parse_and_render_capture_each_caller_config_value_once(self):
        codec, raw = KagScenario(), b'Owned text[p]\n'
        for operation in ('parse', 'render'):
            document = codec.parse(raw, TEXT_CONFIG)
            accesses = []

            class CapturedConfig(Mapping):
                def __iter__(self):
                    return iter(TEXT_CONFIG)

                def __len__(self):
                    return len(TEXT_CONFIG)

                def __getitem__(self, key):
                    accesses.append(key)
                    if accesses.count(key) != 1:
                        raise AssertionError('Caller configuration value was read more than once')
                    return TEXT_CONFIG[key]

            with self.subTest(operation=operation):
                if operation == 'parse':
                    self.assertEqual(codec.parse(raw, CapturedConfig()).raw, raw)
                else:
                    self.assertEqual(codec.render(document, {}, CapturedConfig()), raw)
                self.assertEqual(accesses, list(TEXT_CONFIG))

    def test_mapping_callback_raw_mutation_is_refused_for_noop_and_edit(self):
        codec, raw = KagScenario(), b'Owned text[p]\n'
        for changed in (False, True):
            document = codec.parse(raw, TEXT_CONFIG)
            key = document.units[0].key

            class MutatingMap(Mapping):
                def __iter__(self):
                    object.__setattr__(document, 'raw', b'FORGED OWNED BYTES\n')
                    return iter((key,)) if changed else iter(())

                def __len__(self):
                    return int(changed)

                def __getitem__(self, name):
                    if changed and name == key:
                        return 'Changed owned text'
                    raise KeyError(name)

            with self.subTest(changed=changed), self.assertRaises(FormatError) as raised:
                codec.render(document, MutatingMap(), TEXT_CONFIG)
            self.assertEqual(raised.exception.diagnostic.code, 'snapshot')

    def test_mapping_values_are_captured_once_before_render_and_reparse(self):
        codec, raw = KagScenario(), b'Owned first[r]Owned second[p]\r\n'
        document = codec.parse(raw, TEXT_CONFIG)
        values = {document.units[0].key: 'Changed first', document.units[1].key: 'Changed second'}
        reads = []

        class CountingMap(Mapping):
            def __iter__(self):
                return iter(values)

            def __len__(self):
                return len(values)

            def __getitem__(self, key):
                reads.append(key)
                return values[key]

        self.assertEqual(codec.render(document, CountingMap(), TEXT_CONFIG),
                         b'Changed first[r]Changed second[p]\r\n')
        self.assertEqual(reads, list(values))
        self.assertEqual(document.raw, raw)


if __name__ == '__main__':
    unittest.main()
