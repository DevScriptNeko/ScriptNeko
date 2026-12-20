"""Independent owned RPA binding regressions; no installed game reads."""
from dataclasses import replace
from io import BytesIO
from types import MappingProxyType
import unittest
import zlib

from plugins.vn_renpy_container.archive import (
    HEADER_SIZE, PY2_VARIANT, RPA3ArchiveCodec, RPA3Python2ArchiveCodec, VARIANT,
)
from scriptneko.sdk import GameAssetError
from test_rewrite_renpy_container import fixture, index_data


class RpaBindingTests(unittest.TestCase):
    def variants(self):
        return ((RPA3ArchiveCodec(), {'variant': VARIANT}),
                (RPA3Python2ArchiveCodec(), {'variant': PY2_VARIANT}))

    @staticmethod
    def native():
        return fixture([('owned-a.png', b'AAA'), ('owned-b.png', b'BBB')])

    def refused_before_output(self, codec, config, raw, index):
        for operation in ('read', 'rebuild'):
            source, output = BytesIO(raw), BytesIO()
            with self.subTest(operation=operation), self.assertRaises(GameAssetError) as caught:
                if operation == 'read':
                    codec.read_member(source, index, 'member-000000', output, config)
                else:
                    codec.rebuild(source, index, {}, output, config)
            self.assertEqual(caught.exception.code, 'snapshot')
            self.assertEqual(output.getvalue(), b'')
            self.assertEqual(source.getvalue(), raw)

    def test_hidden_lookup_cannot_redirect_keys_or_accept_a_different_envelope(self):
        class StrSubclass(str):
            pass

        for codec, config in self.variants():
            raw = self.native()
            index = codec.inspect(BytesIO(raw), config)
            first, second = index.members
            maps = (
                MappingProxyType({first.key: second, second.key: second}),
                dict(index._members_by_key),
                MappingProxyType(dict(reversed(tuple(index._members_by_key.items())))),
                MappingProxyType({StrSubclass(m.key): m for m in index.members}),
                MappingProxyType({first.key: replace(first), second.key: second}),
            )
            for mapping in maps:
                with self.subTest(codec=codec.codec_id, mapping=type(mapping).__name__):
                    forged = replace(index)
                    object.__setattr__(forged, '_members_by_key', mapping)
                    self.refused_before_output(codec, config, raw, forged)

    def test_exact_api_member_and_private_entry_types_are_canonical(self):
        class StrSubclass(str):
            pass

        for codec, config in self.variants():
            raw = self.native()
            for field, value in (('api_version', 1.0), ('api_version', True),
                                 ('codec_id', StrSubclass(codec.codec_id))):
                index = codec.inspect(BytesIO(raw), config)
                object.__setattr__(index, field, value)
                self.refused_before_output(codec, config, raw, index)
            for field in ('key', 'name', 'size'):
                index = codec.inspect(BytesIO(raw), config)
                member = index.members[0]
                value = float(member.size) if field == 'size' else StrSubclass(getattr(member, field))
                object.__setattr__(member, field, value)
                self.refused_before_output(codec, config, raw, index)
            for field in ('offset', 'size'):
                index = codec.inspect(BytesIO(raw), config)
                value = float(getattr(index.members[0].state, field))
                object.__setattr__(index.members[0].state, field, value)
                self.refused_before_output(codec, config, raw, index)
            index = codec.inspect(BytesIO(raw), config)
            object.__setattr__(index.members[0].state, 'offset', index.members[1].state.offset)
            self.refused_before_output(codec, config, raw, index)
            for field in ('size', 'index_offset', 'public_key', 'expanded_index', 'protocol'):
                index = codec.inspect(BytesIO(raw), config)
                object.__setattr__(index.state, field, float(getattr(index.state, field)))
                self.refused_before_output(codec, config, raw, index)

    def test_read_captures_private_offset_and_count_before_every_output_callback(self):
        for codec, config in self.variants():
            for trigger in ('tell', 'seek', 'write'):
                raw = self.native()
                source = BytesIO(raw)
                index = codec.inspect(source, config)
                first, second = index.members
                offset, count = first.state.offset, first.size

                class Output(BytesIO):
                    def mutate(self, event):
                        if event == trigger:
                            object.__setattr__(first.state, 'offset', second.state.offset)
                            object.__setattr__(first.state, 'size', count + 3)
                            object.__setattr__(first, 'size', count + 3)

                    def tell(self):
                        self.mutate('tell')
                        return super().tell()

                    def seek(self, *args):
                        self.mutate('seek')
                        return super().seek(*args)

                    def write(self, raw):
                        if raw:
                            object.__setattr__(first.state, 'offset', offset)
                            object.__setattr__(first.state, 'size', count)
                            object.__setattr__(first, 'size', count)
                        else:
                            self.mutate('write')
                        return super().write(raw)

                with self.subTest(codec=codec.codec_id, trigger=trigger):
                    output = Output()
                    codec.read_member(source, index, first.key, output, config)
                    self.assertEqual(output.getvalue(), b'AAA')
                    self.assertEqual(source.getvalue(), raw)

    def test_replacement_callback_cannot_make_a_changed_member_appear_equal(self):
        for codec, config in self.variants():
            raw = self.native()
            source = BytesIO(raw)
            index = codec.inspect(source, config)
            first, second = index.members
            original_offset = first.state.offset

            class Replacement(BytesIO):
                reads = 0

                def read(self, count=-1):
                    self.reads += 1
                    object.__setattr__(first.state, 'offset', second.state.offset if self.reads == 1 else original_offset)
                    return super().read(count)

            output = BytesIO()
            codec.rebuild(source, index, {first.key: Replacement(b'BBB')}, output, config)
            rebuilt = output.getvalue()
            self.assertNotEqual(rebuilt, raw)
            self.assertEqual(rebuilt[HEADER_SIZE:len(raw)], raw[HEADER_SIZE:])
            fresh_source = BytesIO(rebuilt)
            fresh = codec.inspect(fresh_source, config)
            for member in fresh.members:
                sink = BytesIO()
                codec.read_member(fresh_source, fresh, member.key, sink, config)
                self.assertEqual(sink.getvalue(), b'BBB')
            self.assertEqual(source.getvalue(), raw)

    def simultaneous_source_swap(self, codec, config, operation):
        initial = self.native()
        probe = codec.inspect(BytesIO(initial), config)
        index_at = probe.state.index_offset
        original_entries = [(m.name, m.state.offset, m.size) for m in probe.members]
        changed_entries = [('owned-c.png', original_entries[0][1], original_entries[0][2]), original_entries[1]]
        # Stored zlib blocks keep equal-length owned names at exactly the same
        # native size/header/index offset, while their index bytes differ.
        raw = initial[:index_at] + zlib.compress(index_data(original_entries), level=0)
        changed = initial[:index_at] + zlib.compress(index_data(changed_entries), level=0)
        self.assertEqual(len(raw), len(changed))
        self.assertEqual(raw[:HEADER_SIZE], changed[:HEADER_SIZE])
        source = BytesIO(raw)
        index = codec.inspect(source, config)
        replacement_index = codec.inspect(BytesIO(changed), config)

        class Output(BytesIO):
            swapped = False

            def write(self, data):
                if data and not self.swapped:
                    self.swapped = True
                    source.seek(0)
                    source.write(changed)
                    object.__setattr__(index, 'state', replacement_index.state)
                    object.__setattr__(index, 'members', replacement_index.members)
                    object.__setattr__(index, '_members_by_key', replacement_index._members_by_key)
                return super().write(data)

        output = Output()
        with self.assertRaises(GameAssetError) as caught:
            if operation == 'read':
                codec.read_member(source, index, 'member-000000', output, config)
            else:
                codec.rebuild(source, index, {'member-000000': BytesIO(b'OWNED')}, output, config)
        self.assertTrue(output.swapped)
        self.assertEqual(caught.exception.code, 'conflict')

    def test_read_remains_bound_when_source_and_public_snapshot_are_both_replaced(self):
        for codec, config in self.variants():
            with self.subTest(codec=codec.codec_id):
                self.simultaneous_source_swap(codec, config, 'read')

    def test_rebuild_remains_bound_when_source_and_public_snapshot_are_both_replaced(self):
        for codec, config in self.variants():
            with self.subTest(codec=codec.codec_id):
                self.simultaneous_source_swap(codec, config, 'rebuild')


if __name__ == '__main__':
    unittest.main()
