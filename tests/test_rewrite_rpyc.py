"""Owned protocol-2 instructions, not game AST/assets or a serialization runtime."""
from dataclasses import replace
from hashlib import sha256
import struct
import random
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container.compiled import (
    CompiledRpycLiterals, LEGACY_VARIANT, RPC2_VARIANT, _frame,
)
from plugins.vn_renpy_container.compiled_graph import parse_graph
from scriptneko.sdk import Cancellation, Diagnostic, FormatError, PluginContext
from scriptneko.sdk.testing import exercise


LEGACY = {'variant': LEGACY_VARIANT}
RPC2 = {'variant': RPC2_VARIANT}
TRAILER = sha256(b'Owned source provenance, not compiled checksum').digest()[:16]


def text(value):
    raw = value.encode('utf-8')
    return b'X' + struct.pack('<I', len(raw)) + raw


def byte_string(value):
    raw = value.encode('ascii')
    return b'U' + bytes([len(raw)]) + raw


def mapping(items):
    return b'}(' + b''.join(byte_string(key) + value for key, value in items) + b'u'


def sequence(items):
    return b'](' + b''.join(items) + b'e'


def record(kind, attributes, memo=b''):
    return (b'crenpy.ast\n' + kind.encode('ascii') + b'\n)\x81' + memo
            + b'N' + mapping(attributes) + b'\x86b')


def say(value, *, who='a', tail=(), memo=b''):
    return record('Say', [('what', value), ('who', byte_string(who)), *tail], memo)


def payload(records, *, key='unlocked', version=5003000, extra=()):
    metadata = mapping([('version', b'J' + struct.pack('<i', version)), ('key', byte_string(key)), *extra])
    return b'\x80\x02' + metadata + sequence(records) + b'\x86.'


def fixture(records, *, variant=LEGACY_VARIANT, inner=None, inactive=None, **kwargs):
    active = zlib.compress(payload(records, **kwargs) if inner is None else inner)
    if variant == LEGACY_VARIANT:
        return active + TRAILER
    inactive = zlib.compress(payload([say(text('Owned inactive text'))])) if inactive is None else inactive
    return (b'RENPY RPC2' + struct.pack('<III', 1, 46, len(inactive))
            + struct.pack('<III', 2, 46 + len(inactive), len(active)) + bytes(12)
            + inactive + active + TRAILER)


class RpycTests(unittest.TestCase):
    def setUp(self):
        self.codec = CompiledRpycLiterals()
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No network')))

    def failure(self, code, operation):
        with self.assertRaises(FormatError) as caught:
            operation()
        self.assertEqual(caught.exception.diagnostic.code, code)

    def test_optimized_translate_say_requires_explicit_dialect_and_preserves_metadata(self):
        from plugins.vn_renpy_container.compiled import TRANSLATE_SAY_VARIANT
        config = {'variant': TRANSLATE_SAY_VARIANT}
        raw = fixture([record('TranslateSay', [('what', text('Owned optimized line')),
                       ('who', byte_string('actor')), ('identifier', text('owned_anchor')),
                       ('language', b'N'), ('alternate', b'N')])], variant=TRANSLATE_SAY_VARIANT)
        prior = {'variant': 'rpyc-8.3.0.24082114-py3-unlocked-literals-menu-selfref-v2'}
        self.assertEqual(self.codec.parse(raw, prior).units, ())
        document = self.codec.parse(raw, config)
        self.assertEqual([(u.source, u.speaker) for u in document.units], [('Owned optimized line', 'actor')])
        self.assertEqual(self.codec.render(document, {}, config), raw)
        output = self.codec.render(document, {document.units[0].key: 'Owned longer optimized line'}, config)
        after = self.codec.parse(output, config)
        self.assertEqual(after.units[0].source, 'Owned longer optimized line')
        self.assertEqual(after.units[0].speaker, 'actor')
        self.assertEqual(_frame(raw, config['variant']).payload,
                         _frame(output, config['variant']).payload.replace(text('Owned longer optimized line'), text('Owned optimized line')))
        aliased = fixture([record('TranslateSay', [('what', text('Owned shared anchor') + b'q\x01'),
                           ('identifier', b'h\x01')])], variant=TRANSLATE_SAY_VARIANT)
        protected = self.codec.parse(aliased, config)
        self.failure('read_only', lambda: self.codec.render(protected, {protected.units[0].key: 'Changed'}, config))

    def test_both_frames_exact_noop_growth_and_inactive_provenance(self):
        for config in (LEGACY, RPC2):
            with self.subTest(config=config):
                raw = fixture([say(text('Owned speech')), say(text('Owned later'))], variant=config['variant'])
                document = self.codec.parse(raw, config)
                self.assertEqual([unit.source for unit in document.units], ['Owned speech', 'Owned later'])
                self.assertEqual(document.units[0].speaker, 'a')
                self.assertEqual(self.codec.render(document, {}, config), raw)
                self.assertEqual(self.codec.render(document, {u.key: u.source for u in document.units}, config), raw)
                output = self.codec.render(document, {document.units[0].key: 'Owned substantially longer Unicode 日本語'}, config)
                reparsed = self.codec.parse(output, config)
                self.assertEqual(reparsed.units[1], document.units[1])
                self.assertEqual(reparsed.units[0].source, 'Owned substantially longer Unicode 日本語')
                self.assertEqual(output[-16:], raw[-16:])
                if config == RPC2:
                    self.assertEqual(_frame(raw, config['variant']).inactive, _frame(output, config['variant']).inactive)

    def test_menu_translate_strings_and_opaque_code_remain_unchanged(self):
        menu = record('Menu', [('items', sequence([text('Owned choice') + text('owned_condition') + sequence([]) + b'\x87']))])
        translated = record('TranslateString', [('old', text('Owned immutable anchor')), ('new', text('Owned translation'))])
        opaque = record('Python', [('code', text('Owned opaque Python source'))])
        raw = fixture([menu, translated, opaque, say(text('Owned later'))])
        document = self.codec.parse(raw, LEGACY)
        self.assertEqual([u.source for u in document.units], ['Owned choice', 'Owned translation', 'Owned later'])
        output = self.codec.render(document, {document.units[0].key: 'Owned changed caption'}, LEGACY)
        original = _frame(raw, LEGACY_VARIANT).payload
        edited = _frame(output, LEGACY_VARIANT).payload
        self.assertEqual(edited.replace(text('Owned changed caption'), text('Owned choice')), original)
        self.assertIn(text('Owned immutable anchor'), edited)
        self.assertIn(text('owned_condition'), edited)
        self.assertIn(text('Owned opaque Python source'), edited)

    def test_new_exact_dialects_preserve_unselected_say_metadata(self):
        for variant in ('rpyc-7.1.3.1092-unlocked-literals-v1',
                        'rpyc-7.3.2.320-unlocked-literals-v1',
                        'rpyc-8.3.0.24082114-py3-unlocked-literals-v1'):
            with self.subTest(variant=variant):
                config = {'variant': variant}
                raw = fixture([say(text('Owned speech'), tail=[('explicit_identifier', text('opaque-id'))])],
                              variant=variant)
                document = self.codec.parse(raw, config)
                output = self.codec.render(document, {document.units[0].key: 'Owned longer speech'}, config)
                before = _frame(raw, variant)
                after = _frame(output, variant)
                self.assertEqual(before.inactive, after.inactive)
                self.assertEqual(before.trailer, after.trailer)
                self.assertEqual(after.payload.replace(text('Owned longer speech'), text('Owned speech')),
                                 before.payload)

    def test_scalar_memo_aliases_have_one_consistent_unit_and_cycle_is_inert(self):
        raw = fixture([say(text('Owned shared') + b'q\x01', memo=b'q\x04', tail=[('next', b'h\x04')]),
                       say(b'h\x01', who='b')])
        document = self.codec.parse(raw, LEGACY)
        self.assertEqual(len(document.units), 1)
        self.assertIsNone(document.units[0].speaker)
        output = self.codec.render(document, {document.units[0].key: 'Owned shared edit'}, LEGACY)
        graph = parse_graph(_frame(output, LEGACY_VARIANT).payload)
        self.assertEqual(sum(node.value == 'Owned shared edit' for node in graph.nodes), 1)
        self.assertIn(b'h\x04', _frame(output, LEGACY_VARIANT).payload)

    def test_alias_into_expression_or_old_anchor_is_explicit_readonly(self):
        for opaque in (record('Python', [('code', b'h\x01')]),
                       record('TranslateString', [('old', b'h\x01'), ('new', text('Owned new'))])):
            raw = fixture([say(text('Owned shared') + b'q\x01'), opaque])
            document = self.codec.parse(raw, LEGACY)
            first = document.units[0]
            self.assertIn('read_only_literal', [d.code for d in document.diagnostics])
            self.failure('read_only', lambda: self.codec.render(document, {first.key: 'Changed'}, LEGACY))
            self.assertEqual(self.codec.render(document, {first.key: first.source}, LEGACY), raw)

    def test_shared_state_dictionary_is_readonly_and_projection_work_is_bounded(self):
        import plugins.vn_renpy_container.compiled as module
        attrs = mapping([('what', text('Owned shared state')), ('who', byte_string('a')),
                         *((f'opaque_{index}', b'N') for index in range(128))])
        first = b'crenpy.ast\nSay\n)\x81N' + attrs + b'q\x07\x86b'
        shared = b'crenpy.ast\nSay\n)\x81Nh\x07\x86b'
        raw = fixture([first, *([shared] * 100)])
        with patch.object(module, '_text_name', wraps=module._text_name) as names:
            document = self.codec.parse(raw, LEGACY)
        self.assertLess(names.call_count, 400)
        self.assertEqual(len(document.units), 1)
        self.failure('read_only', lambda: self.codec.render(document, {document.units[0].key: 'Changed'}, LEGACY))

    def test_menu_list_shared_with_opaque_record_is_readonly(self):
        rows = sequence([text('Owned shared choice') + text('owned_condition') + sequence([]) + b'\x87']) + b'q\x07'
        raw = fixture([record('Menu', [('items', rows)]), record('Python', [('opaque', b'h\x07')])])
        document = self.codec.parse(raw, LEGACY)
        self.assertEqual(len(document.units), 1)
        self.failure('read_only', lambda: self.codec.render(document, {document.units[0].key: 'Changed'}, LEGACY))

    def test_shared_dictionary_classification_never_repeats_full_iteration(self):
        import plugins.vn_renpy_container.compiled as module
        class Once(dict):
            traversals = 0

            def items(self):
                self.traversals += 1
                if self.traversals > 1:
                    raise AssertionError('A class/dictionary pair was traversed twice')
                return super().items()
        original, maps = module._dictionary, {}

        def guarded(graph, index, cache=None):
            values = original(graph, index, cache)
            if values is None:
                return None
            if index not in maps:
                maps[index] = Once(values)
            return maps[index]
        attrs = mapping([('what', text('Owned shared map')), ('who', byte_string('a')),
                         *((f'opaque_{index}', b'N') for index in range(128))])
        first = b'crenpy.ast\nSay\n)\x81N' + attrs + b'q\x07\x86b'
        shared = b'crenpy.ast\nSay\n)\x81Nh\x07\x86b'
        with patch.object(module, '_dictionary', side_effect=guarded):
            document = self.codec.parse(fixture([first, *([shared] * 100)]), LEGACY)
        self.assertEqual(sum(value.traversals for value in maps.values()), 1)
        self.assertEqual(len(document.units), 1)
        self.failure('read_only', lambda: self.codec.render(document, {document.units[0].key: 'Changed'}, LEGACY))

    def test_whole_text_object_alias_through_opaque_state_or_reducer_is_readonly(self):
        for opaque in (record('Python', [('code', b'h\x07')]),
                       record('OpaqueUnknown', [('next', b'h\x07')]),
                       b'cowned_symbol\nconsume\nh\x07\x85R'):
            raw = fixture([say(text('Owned indirectly shared text'), memo=b'q\x07'), opaque])
            document = self.codec.parse(raw, LEGACY)
            self.assertEqual([u.source for u in document.units], ['Owned indirectly shared text'])
            self.failure('read_only', lambda: self.codec.render(document, {document.units[0].key: 'Changed'}, LEGACY))
            self.assertEqual(self.codec.render(document, {}, LEGACY), raw)

    def test_known_ast_structural_blocks_retain_editability(self):
        child = say(text('Owned nested text'))
        raw = fixture([record('Label', [('block', sequence([child])), ('name', byte_string('owned_label'))])])
        document = self.codec.parse(raw, LEGACY)
        output = self.codec.render(document, {document.units[0].key: 'Owned nested edit'}, LEGACY)
        self.assertEqual(self.codec.parse(output, LEGACY).units[0].source, 'Owned nested edit')

    def test_conditions_and_invalid_structural_shapes_do_not_hide_object_aliases(self):
        for holder in (record('Menu', [('items', sequence([text('Owned caption') + b'h\x07' + b'N\x87']))]),
                       record('If', [('entries', sequence([b'h\x07' + sequence([]) + b'\x86']))]),
                       record('Label', [('block', b'h\x07')]),
                       record('Say', [('what', text('Owned separate')), ('next', sequence([b'h\x07']))])):
            raw = fixture([say(text('Owned indirect condition'), memo=b'q\x07'), holder])
            document = self.codec.parse(raw, LEGACY)
            unit = next(unit for unit in document.units if unit.source == 'Owned indirect condition')
            self.failure('read_only', lambda: self.codec.render(document, {unit.key: 'Changed'}, LEGACY))

    def test_translate_block_is_only_known_in_the_pinned_699_dialect(self):
        records = [record('TranslateBlock', [('block', sequence([say(text('Owned nested text'))]))])]
        legacy = self.codec.parse(fixture(records), LEGACY)
        self.failure('read_only', lambda: self.codec.render(legacy, {legacy.units[0].key: 'Changed'}, LEGACY))
        modern = self.codec.parse(fixture(records, variant=RPC2_VARIANT), RPC2)
        output = self.codec.render(modern, {modern.units[0].key: 'Changed'}, RPC2)
        self.assertEqual(self.codec.parse(output, RPC2).units[0].source, 'Changed')

    def test_symbolic_global_reduce_build_never_resolve_or_execute(self):
        dangerous = b'cos\nsystem\n' + text('Owned inert reducer argument') + b'\x85R' + mapping([('opaque', text('Owned state'))]) + b'b'
        raw = fixture([dangerous, say(text('Owned safe speech'))])
        with patch('os.system', side_effect=AssertionError('Do not execute GLOBAL/REDUCE')):
            document = self.codec.parse(raw, LEGACY)
            self.assertEqual(len(document.units), 1)
            output = self.codec.render(document, {document.units[0].key: 'Changed safe speech'}, LEGACY)
        self.assertIn(dangerous, _frame(output, LEGACY_VARIANT).payload)

    def test_controls_preserved_no_insertion_removal_reordering_or_mutation(self):
        raw = fixture([say(text('Owned {b}speech{/b} [owned[index]!q] {{ literal [[ escape'))])
        document = self.codec.parse(raw, LEGACY)
        key = document.units[0].key
        target = 'Changed {b}text{/b} [owned[index]!q] {{ literal [[ escape'
        output = self.codec.render(document, {key: target}, LEGACY)
        self.assertEqual(self.codec.parse(output, LEGACY).units[0].source, target)
        for target in ('Missing tokens', '{i}Changed{/i} [owned[index]!q] {{ [[',
                       '{/b}Changed{b} [owned[index]!q] {{ [[', '{b}Changed{/b} [other] {{ [[',
                       '{b}Changed{/b} [owned[index]!q] {{ [[ {nw}', 'Owned\x00', 'Owned\ud800'):
            self.failure('control', lambda: self.codec.render(document, {key: target}, LEGACY))

    def test_empty_targets_keep_tokens_and_stable_later_keys_and_harness(self):
        for first in ('Owned plain', 'Owned {b}text{/b} [owned]'):
            raw = fixture([say(text(first)), say(text('Owned later'))])
            document = self.codec.parse(raw, LEGACY)
            target = {document.units[0].key: ''}
            output = self.codec.render(document, target, LEGACY)
            self.assertEqual(self.codec.parse(output, LEGACY).units, document.units[1:])
            frame = _frame(output, LEGACY_VARIANT).payload
            self.assertIn(text('' if first == 'Owned plain' else '{b}{/b}[owned]'), frame)
            context = PluginContext('vn_renpy_container')
            context.register_format(self.codec)
            self.assertEqual(exercise(context, formats=[(self.codec.format_id, raw, LEGACY, target)])[0], output)

    def test_escaped_percent_is_editable_only_when_preserved_as_ordered_control(self):
        raw = fixture([say(text('Owned 100%% {b}test{/b}'))])
        document = self.codec.parse(raw, LEGACY)
        key = document.units[0].key
        output = self.codec.render(document, {key: 'Changed 100%% {b}result{/b}'}, LEGACY)
        self.assertEqual(self.codec.parse(output, LEGACY).units[0].source, 'Changed 100%% {b}result{/b}')
        for target in ('Changed 100%', 'Changed 100%% result', '{b}Changed{/b} 100%%',
                       'Changed 100%% {b}result{/b} %s', 'Changed 100\\%% {b}result{/b}'):
            self.failure('control', lambda: self.codec.render(document, {key: target}, LEGACY))

    def test_legacy_mapping_substitutions_are_opaque_ordered_tokens(self):
        raw = fixture([say(text('Hello %(player)s and %(friend_2)s {b}today{/b}'))])
        document = self.codec.parse(raw, LEGACY)
        key = document.units[0].key
        target = 'Witaj %(player)s oraz %(friend_2)s {b}dzisiaj{/b}'
        output = self.codec.render(document, {key: target}, LEGACY)
        self.assertEqual(self.codec.parse(output, LEGACY).units[0].source, target)
        for target in ('Witaj %(friend_2)s oraz %(player)s {b}dzisiaj{/b}',
                       'Witaj %(player)s {b}dzisiaj{/b}',
                       'Witaj %(other)s oraz %(friend_2)s {b}dzisiaj{/b}',
                       'Witaj %(player)r oraz %(friend_2)s {b}dzisiaj{/b}',
                       'Witaj %(player)05s oraz %(friend_2)s {b}dzisiaj{/b}',
                       'Witaj \\%(player)s oraz %(friend_2)s {b}dzisiaj{/b}'):
            with self.subTest(target=target):
                self.failure('control', lambda: self.codec.render(document, {key: target}, LEGACY))

    def test_zero_width_space_is_preserved_without_admitting_other_invisible_controls(self):
        raw = fixture([say(text('Owned one\u200btwo {b}test{/b}'))])
        document = self.codec.parse(raw, LEGACY)
        key = document.units[0].key
        target = 'Changed one\u200btwo {b}result{/b}'
        output = self.codec.render(document, {key: target}, LEGACY)
        self.assertEqual(self.codec.parse(output, LEGACY).units[0].source, target)
        for target in ('Changed one two {b}result{/b}', 'Changed one\u200b\u200btwo {b}result{/b}',
                       'Changed one\u200dtwo {b}result{/b}', '{b}Changed{/b} one\u200btwo'):
            with self.subTest(target=repr(target)):
                self.failure('control', lambda: self.codec.render(document, {key: target}, LEGACY))

    def test_unsupported_controls_readable_but_readonly_and_empty_source_omitted(self):
        raw = fixture([say(text('Owned 100% text')), say(text('Owned malformed [field')),
                       say(text('')), say(text('Owned later'))])
        document = self.codec.parse(raw, LEGACY)
        self.assertEqual(len(document.units), 3)
        for unit in document.units[:2]:
            self.failure('read_only', lambda: self.codec.render(document, {unit.key: 'Changed'}, LEGACY))

    def test_snapshot_all_types_fields_and_private_spans_must_match(self):
        raw = fixture([say(text('Owned'))])
        document = self.codec.parse(raw, LEGACY)
        span = document.state.spans[0]
        for forged in (replace(document, api_version=True), replace(document, units=()),
                       replace(document, diagnostics=(Diagnostic('forged', 'Owned forged diagnostic'),)),
                       replace(document, state=replace(document.state, slot=1.0)),
                       replace(document, state=replace(document.state, spans=(replace(span, start=float(span.start)),))),
                       replace(document, state=replace(document.state, spans=(replace(span, editable=1),)))):
            self.failure('snapshot', lambda: self.codec.render(forged, {}, LEGACY))

    def test_unknown_keys_config_variants_and_lock_refuse(self):
        raw = fixture([say(text('Owned'))])
        document = self.codec.parse(raw, LEGACY)
        self.failure('unknown_key', lambda: self.codec.render(document, {'other': 'Changed'}, LEGACY))
        for config in ({}, {'variant': LEGACY_VARIANT, 'guess': True}, {'variant': True}):
            self.failure('config', lambda: self.codec.parse(raw, config))
        self.failure('variant', lambda: self.codec.parse(raw, RPC2))
        self.failure('variant', lambda: self.codec.parse(fixture([], variant=RPC2_VARIANT), LEGACY))
        self.failure('locked', lambda: self.codec.parse(fixture([], key='Owned non-default lock'), LEGACY))
        self.failure('script_version', lambda: self.codec.parse(fixture([], version=1), LEGACY))

    def test_compression_checksum_trailing_and_rpc2_offsets_fail_closed(self):
        raw = fixture([say(text('Owned'))])
        broken = bytearray(raw)
        broken[-17] ^= 1
        for source in (bytes(broken), raw[:-1], raw + b'\x00', raw[:-16] + zlib.compress(b'Owned') + raw[-16:]):
            self.failure('compression', lambda: self.codec.parse(source, LEGACY))
        raw = fixture([say(text('Owned'))], variant=RPC2_VARIANT)
        for offset, value in ((10, 2), (14, 47), (26, 0), (34, 1), (42, 1)):
            broken = bytearray(raw)
            struct.pack_into('<I', broken, offset, value)
            self.failure('slot_layout', lambda: self.codec.parse(bytes(broken), RPC2))

    def test_protocol_memo_stack_opcode_and_literal_budgets(self):
        for stream, code in ((b'\x80\x03N.', 'pickle_protocol'), (b'\x80\x02h\x00.', 'pickle_memo'),
                             (b'\x80\x02Nq\x01q\x01.', 'pickle_memo'), (b'\x80\x02(\x86.', 'pickle_stack'),
                             (b'\x80\x02Powned\n.', 'pickle_opcode'), (b'\x80\x02\x82\x01.', 'pickle_opcode'),
                             (b'\x80\x02N..', 'pickle_stack'), (b'\x80\x02X\xff\xff\xff\xff', 'limit')):
            self.failure(code, lambda: parse_graph(stream))
        with patch('plugins.vn_renpy_container.compiled_graph.MAX_MARKS', 4):
            self.failure('limit', lambda: parse_graph(b'\x80\x02' + b'(' * 5 + b'N.'))
        with patch('plugins.vn_renpy_container.compiled_graph.MAX_NODES', 2):
            self.failure('limit', lambda: parse_graph(b'\x80\x02NNN\x87.'))

    def test_owned_mutation_inputs_never_escape_as_runtime_exceptions(self):
        original = payload([say(text('Owned {b}speech{/b}')), record('Python', [('opaque', text('Owned data'))])])
        rng = random.Random(654319)
        for _ in range(500):
            changed = bytearray(original)
            for _ in range(rng.randrange(1, 4)):
                changed[rng.randrange(len(changed))] ^= 1 << rng.randrange(8)
            raw = fixture([], inner=bytes(changed))
            try:
                document = self.codec.parse(raw, LEGACY)
                self.assertEqual(self.codec.render(document, {}, LEGACY), raw)
            except FormatError:
                pass

    def test_cancellation_is_propagated_in_parse_and_changed_render(self):
        raw = fixture([say(text('Owned'))])
        cancel = Cancellation(lambda: True)
        with self.assertRaises(Exception) as caught:
            CompiledRpycLiterals(cancel).parse(raw, LEGACY)
        self.assertEqual(caught.exception.code, 'cancelled')
        document = self.codec.parse(raw, LEGACY)
        self.codec.cancellation = cancel
        with self.assertRaises(Exception) as caught:
            self.codec.render(document, {document.units[0].key: 'Changed'}, LEGACY)
        self.assertEqual(caught.exception.code, 'cancelled')


if __name__ == '__main__':
    unittest.main()
