# SPDX-License-Identifier: GPL-3.0-only
"""Owned instructions prove opaque container events never make text editable."""
from dataclasses import replace
import struct
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container.compiled import (
    ADDED_LEGACY_VARIANT, ADDED_RPC2_VARIANTS, ADDED_VARIANTS,
    CompiledRpycLiterals, FRAMED_VARIANT, LEGACY_VARIANT, RPC2_VARIANT, _frame,
)
from plugins.vn_renpy_container.compiled_graph import parse_graph
from scriptneko.sdk import FormatError
from tests.test_renpy_framed85 import frame, word


TRAILER = b'OWNED-SOURCE-MD5'


def text(value):
    raw = value.encode('utf-8')
    return b'X' + struct.pack('<I', len(raw)) + raw


def binary(value):
    return b'U' + bytes([len(value)]) + value


def mapping(values):
    return b'}(' + b''.join(binary(k.encode('ascii')) + v for k, v in values) + b'u'


def say(value, memo=b''):
    return (b'crenpy.ast\nSay\n)\x81' + memo + b'N'
            + mapping([('what', value), ('who', binary(b'owned'))]) + b'\x86b')


def symbolic(items=b'', *, mutation=b'', constructor=b'\x81', memo=b'', state=b''):
    return b'cowned\nOpaque\n)' + constructor + memo + items + mutation + state


def payload(records):
    return (b'\x80\x02' + mapping([('version', b'J' + struct.pack('<i', 5003000)),
                                 ('key', binary(b'unlocked'))])
            + b'](' + b''.join(records) + b'e\x86.')


def dialect_payload(variant, editable):
    if variant != FRAMED_VARIANT:
        opaque = symbolic(b'(' + binary(b'owned_key') + text('Owned opaque') + b'u')
        return payload([opaque, say(text(editable)), say(text('Owned later'))])

    # Ren'Py 8.5 uses protocol 5, STACK_GLOBAL and framed Unicode instructions.
    # Keep the second line in its own frame to detect unrelated length edits.
    meta = b'}(' + word('version') + b'J' + struct.pack('<i', 5003000) + word('key') + word('unlocked') + b'u'
    opaque = word('owned') + word('Opaque') + b'\x93)\x81(' + word('owned_key') + word('Owned opaque') + b'u'

    def speech(value):
        return (word('renpy.ast') + word('Say') + b'\x93)\x81N}(' + word('who') + word('owned')
                + word('what') + text(value) + b'u\x86b')

    return b'\x80\x05' + frame(meta + b'](' + opaque + speech(editable)) + frame(speech('Owned later') + b'e\x86.')


def fixture(records, variant, *, inner=None):
    active = zlib.compress(payload(records) if inner is None else inner)
    if variant in (LEGACY_VARIANT, ADDED_LEGACY_VARIANT):
        return active + TRAILER
    inactive = zlib.compress(payload([say(text('Owned inactive'))]))
    return (b'RENPY RPC2' + struct.pack('<III', 1, 46, len(inactive))
            + struct.pack('<III', 2, 46 + len(inactive), len(active)) + bytes(12)
            + inactive + active + TRAILER)


class AddedRenpyDialectTests(unittest.TestCase):
    def setUp(self):
        self.codec = CompiledRpycLiterals()
        self.config = {'variant': sorted(ADDED_RPC2_VARIANTS)[0]}

    def failure(self, code, action):
        with self.assertRaises(FormatError) as caught:
            action()
        self.assertEqual(caught.exception.diagnostic.code, code)

    def test_all_exact_added_versions_preserve_other_instructions_and_framing(self):
        for variant in sorted(ADDED_VARIANTS):
            with self.subTest(variant=variant):
                raw = fixture([], variant, inner=dialect_payload(variant, 'Owned editable'))
                config = {'variant': variant}
                doc = self.codec.parse(raw, config)
                self.assertEqual([u.source for u in doc.units], ['Owned editable', 'Owned later'])
                self.assertEqual(self.codec.render(doc, {}, config), raw)
                self.assertEqual(self.codec.render(doc, {u.key:u.source for u in doc.units}, config), raw)
                out = self.codec.render(doc, {doc.units[0].key:'Owned longer editable 日本語'}, config)
                before, after = _frame(raw, variant), _frame(out, variant)
                self.assertEqual(after.payload, dialect_payload(variant, 'Owned longer editable 日本語'))
                self.assertEqual(before.inactive, after.inactive)
                self.assertEqual(out[-16:], raw[-16:])
                self.assertEqual(self.codec.parse(out, config).units[1], doc.units[1])

    def test_old_dialects_remain_strict_about_symbolic_item_operations(self):
        for variant in (LEGACY_VARIANT, RPC2_VARIANT):
            raw = fixture([symbolic(b'(' + binary(b'key') + b'Nu'), say(text('Owned'))], variant)
            self.failure('pickle_stack', lambda:self.codec.parse(raw, {'variant':variant}))
        self.failure('config', lambda:self.codec.validate_config({'variant':'rpyc-7.1-unlocked-literals-v1'}))

    def test_opaque_item_alias_makes_direct_literal_readonly(self):
        for constructor in (b'\x81', b'R'):
            raw = fixture([say(text('Owned shared') + b'q\x01'),
                           symbolic(b'(' + binary(b'key') + b'h\x01u', constructor=constructor)], self.config['variant'])
            doc = self.codec.parse(raw, self.config)
            self.assertEqual(len(doc.units), 1)
            self.failure('read_only', lambda:self.codec.render(doc, {doc.units[0].key:'Changed'}, self.config))
            self.assertEqual(self.codec.render(doc, {}, self.config), raw)
            graph = parse_graph(_frame(raw, self.config['variant']).payload, symbolic_items=True)
            target = next(n for n in graph.nodes if n.items_applied)
            self.assertEqual(len(target.children), 2)
            node = next(i for i,n in enumerate(graph.nodes) if n.value == 'Owned shared')
            self.assertTrue(any(edge < -1 for _,edge in graph.incoming[node]))

    def test_empty_mutation_of_known_say_taints_target_and_its_state(self):
        for event in (b'(e', b'(u'):
            raw = fixture([say(text('Owned hidden')) + event, say(text('Owned free'))], self.config['variant'])
            doc = self.codec.parse(raw, self.config)
            self.assertEqual([u.source for u in doc.units], ['Owned free'])
            out = self.codec.render(doc, {doc.units[0].key:'Owned edited'}, self.config)
            self.assertIn(text('Owned hidden'), _frame(out, self.config['variant']).payload)

    def test_item_state_constructor_aliases_and_cycles_remain_opaque(self):
        shared = say(text('Owned shared'), memo=b'q\x02')
        cases = [
            symbolic(b'(' + binary(b'key') + b'h\x02u'),
            b'cowned\nOpaque\nh\x02\x85\x81(e',
            symbolic(b'(e', state=b'Nh\x02\x86b'),
        ]
        for opaque in cases:
            doc = self.codec.parse(fixture([shared, opaque], self.config['variant']), self.config)
            self.failure('read_only', lambda:self.codec.render(doc, {doc.units[0].key:'Changed'}, self.config))
        cyclic = symbolic(b'(' + binary(b'self') + b'h\x03u', memo=b'q\x03')
        doc = self.codec.parse(fixture([cyclic, say(text('Owned free'))], self.config['variant']), self.config)
        self.assertEqual([u.source for u in doc.units], ['Owned free'])
        self.codec.render(doc, {doc.units[0].key:'Changed free'}, self.config)

    def test_wrong_builtin_primitive_and_odd_dictionary_shapes_fail(self):
        for record in (b'N(' + binary(b'key') + b'Nu', b'}(Ne', b'](' + binary(b'key') + b'Nu', symbolic(b'(' + binary(b'odd') + b'u')):
            self.failure('pickle_stack', lambda:self.codec.parse(fixture([record], self.config['variant']), self.config))

    def test_edge_budget_includes_opaque_items_and_cancellation_visits_them(self):
        import plugins.vn_renpy_container.compiled_graph as graph_module
        raw = b'\x80\x02' + symbolic(b'(' + b'N' * 12 + b'e') + b'.'
        with patch.object(graph_module, 'MAX_EDGES', 8):
            self.failure('limit', lambda:parse_graph(raw, symbolic_items=True))
        class Counter:
            def __init__(self):
                self.count = 0
            def check(self):
                self.count += 1
        counter = Counter()
        graph = parse_graph(raw, counter, symbolic_items=True)
        self.assertGreater(counter.count, graph.operations + 24)
        self.failure('config', lambda:parse_graph(raw, symbolic_items=1))

    def test_snapshot_config_and_unknown_opcodes_still_fail(self):
        raw = fixture([say(text('Owned'))], self.config['variant'])
        doc = self.codec.parse(raw, self.config)
        other = next(v for v in ADDED_RPC2_VARIANTS if v != self.config['variant'])
        forged = replace(doc, state=replace(doc.state, variant=other))
        self.failure('snapshot', lambda:self.codec.render(forged, {}, self.config))
        unsupported = b'\x80\x02\x97.'
        self.failure('pickle_opcode', lambda:parse_graph(unsupported, symbolic_items=True))

    def test_added_speaker_identifier_is_bounded_before_regex_scan(self):
        import plugins.vn_renpy_container.compiled as module
        class ShortNames:
            def fullmatch(self, value):
                if len(value) > 256:
                    raise AssertionError('Unbounded speaker scan')
                return True
        record = (b'crenpy.ast\nSay\n)\x81N'
                  + mapping([('what', text('Owned speech')), ('who', text('a' * 65536))]) + b'\x86b')
        with patch.object(module, '_NAME', ShortNames()):
            doc = self.codec.parse(fixture([record], self.config['variant']), self.config)
        self.assertEqual(len(doc.units), 1)
        self.assertIsNone(doc.units[0].speaker)


if __name__ == '__main__':
    unittest.main()
