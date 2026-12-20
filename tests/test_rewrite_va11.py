"""Owned text fixtures only. No original VA11 dialogue or character names."""
from dataclasses import replace
from unittest import TestCase, main
from unittest.mock import patch
import random

from plugins.vn_gamemaker.plugin import setup
from plugins.vn_gamemaker.scenario_va11 import Va11Script, VARIANT
from scriptneko.sdk import Cancellation, FormatError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}
PREFIX = '[E:1][XS:guide,1][C:13]Guide:[C:C] '
RAW = (PREFIX + 'Owned opening#[P:3]second phrase.[STOPLIP:]\r\n'
       '[E:2][C:7]Visitor:[C:C] Other owned sentence.[STOPLIP:]\r\n').encode()


class Va11Tests(TestCase):
    def setUp(self):
        self.codec = Va11Script()
        self.doc = self.codec.parse(RAW, CONFIG)

    def test_public_setup_and_exercise_variable_length_unicode_empty(self):
        context = PluginContext('vn_gamemaker')
        setup(context)
        self.assertEqual(set(context.formats), {'vn_gamemaker:va11-txt'})
        self.assertEqual(set(context.archive_codecs), {'vn_gamemaker:loose', 'vn_gamemaker:va11-native-png-pages'})
        self.assertFalse(context.game_profiles)
        key = self.doc.units[0].key
        for target in ('Short', 'Longer owned sentence for this fixture only.', 'Zażółć gęślą', ''):
            with self.subTest(target=target):
                result = exercise(context, formats=[(self.codec.format_id, RAW, CONFIG, {key: target})])[0]
                self.assertEqual(result, RAW.replace(b'Owned opening', target.encode(), 1))

    def test_source_labels_commands_speaker_and_anchors_are_distinct(self):
        self.assertEqual([u.source for u in self.doc.units],
                         ['Owned opening', 'second phrase.', 'Other owned sentence.'])
        self.assertEqual([u.speaker for u in self.doc.units], ['Guide', 'Guide', 'Visitor'])
        self.assertEqual(self.codec.render(self.doc, {}, CONFIG), RAW)
        self.assertEqual(self.codec.render(self.doc, {u.key: u.source for u in self.doc.units}, CONFIG), RAW)

    def test_bom_line_endings_and_literal_edge_whitespace_remain_exact(self):
        raw = b'\xef\xbb\xbf[E:1] \tFirst.\t #[P:3] Second.  [STOPLIP:]\r\n[E:2]Last.\n'
        doc = self.codec.parse(raw, CONFIG)
        output = self.codec.render(doc, {doc.units[0].key: 'New.'}, CONFIG)
        self.assertEqual(output, raw.replace(b'First.', b'New.', 1))

    def test_empty_slot_does_not_shift_later_keys(self):
        keys = [u.key for u in self.doc.units]
        output = self.codec.render(self.doc, {keys[0]: ''}, CONFIG)
        after = self.codec.parse(output, CONFIG)
        self.assertEqual([u.key for u in after.units], keys[1:])
        self.assertEqual([u.source for u in after.units], [u.source for u in self.doc.units[1:]])

    def test_opaque_bracket_line_is_retained_whole_with_warning(self):
        for line in ('Words [broken', 'Words ]broken', 'Words [lower:arg]', 'Words [UNKNOWN]', 'Words [A:[B:x]]'):
            with self.subTest(line=line):
                raw = (line + '\r\n[E:2]Owned visible line.[STOPLIP:]').encode()
                doc = self.codec.parse(raw, CONFIG)
                self.assertEqual([u.source for u in doc.units], ['Owned visible line.'])
                self.assertTrue(doc.diagnostics)
                edited = self.codec.render(doc, {doc.units[0].key: 'Changed.'}, CONFIG)
                self.assertEqual(edited, raw.replace(b'Owned visible line.', b'Changed.'))

    def test_targets_cannot_inject_tags_wrap_newlines_or_spacing(self):
        key = self.doc.units[0].key
        for target in ('[E:2]', 'a]b', 'a#b', 'a\r\nb', 'a\0b', ' leading', 'trailing ',
                       '\tbad', 'a\u2028b', 'a\x85b', 'a\u200bb', '\ud800'):
            with self.subTest(target=target), self.assertRaises(FormatError):
                self.codec.render(self.doc, {key: target}, CONFIG)

    def test_unknown_keys_config_encoding_and_source_limit_are_rejected(self):
        with self.assertRaises(FormatError):
            self.codec.render(self.doc, {'missing': 'text'}, CONFIG)
        for config in ({}, {'variant': 'auto'}, {**CONFIG, 'execute': True}):
            with self.subTest(config=config), self.assertRaises(FormatError):
                self.codec.parse(RAW, config)
        with self.assertRaises(FormatError):
            self.codec.parse(b'\xff\xfeA\0', CONFIG)
        with patch('plugins.vn_gamemaker.scenario_va11.MAX_BYTES', 10), self.assertRaises(FormatError):
            self.codec.parse(RAW, CONFIG)

    def test_private_span_raw_or_units_tamper_cannot_write_elsewhere(self):
        key = self.doc.units[0].key
        for state in (replace(self.doc.state, spans=((key, 0, 4),)),
                      replace(self.doc.state, spans=((key, len(RAW) + 50, len(RAW) + 54),))):
            with self.subTest(state=state.spans), self.assertRaises(FormatError):
                self.codec.render(replace(self.doc, state=state), {key: 'Owned'}, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(replace(self.doc, raw=RAW.replace(b'[E:1]', b'[E:9]')), {key: 'Owned'}, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(replace(self.doc, units=()), {}, CONFIG)

    def test_speaker_role_changes_cannot_be_created_by_literal_target(self):
        raw = b'[C:13]Unlabelled[C:C] next literal.[STOPLIP:]'
        doc = self.codec.parse(raw, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {doc.units[0].key: 'Label:'}, CONFIG)

    def test_tags_are_never_evaluated_and_controls_are_not_units(self):
        raw = b'[E:1][RUN:__import__(evil)][C:2]Guide:[C:C] Owned.[STOPLIP:]'
        doc = self.codec.parse(raw, CONFIG)
        self.assertEqual([u.source for u in doc.units], ['Owned.'])
        self.assertEqual(self.codec.render(doc, {doc.units[0].key: 'Other.'}, CONFIG),
                         raw.replace(b'Owned.', b'Other.'))

    def test_token_line_and_tag_budgets_are_bounded(self):
        for constant, limit in (('MAX_TOKENS', 1), ('MAX_LINE', 4), ('MAX_UNITS', 1)):
            with patch('plugins.vn_gamemaker.scenario_va11.' + constant, limit), self.assertRaises(FormatError):
                self.codec.parse(RAW, CONFIG)
        with patch('plugins.vn_gamemaker.scenario_va11.MAX_TAG', 3):
            doc = self.codec.parse(RAW, CONFIG)
            self.assertFalse(doc.units)
            self.assertTrue(doc.diagnostics)

    def test_utf8_line_and_target_budget_counts_bytes_not_codepoints(self):
        with patch('plugins.vn_gamemaker.scenario_va11.MAX_LINE', 4):
            with self.assertRaises(FormatError) as error:
                self.codec.parse('ąąą'.encode('utf-8'), CONFIG)
            self.assertEqual(error.exception.diagnostic.code, 'limit')
            document = self.codec.parse(b'A', CONFIG)
            with self.assertRaises(FormatError) as error:
                self.codec.render(document, {document.units[0].key: 'ąąą'}, CONFIG)
            self.assertEqual(error.exception.diagnostic.code, 'limit')
            self.assertEqual(self.codec.render(document, {document.units[0].key: 'ąą'}, CONFIG), 'ąą'.encode('utf-8'))

    def test_cancellation_and_small_mutations_do_not_execute_input(self):
        with self.assertRaises(PluginError):
            Va11Script(Cancellation(lambda: True)).parse(RAW, CONFIG)
        generator = random.Random(447531)
        for _ in range(80):
            raw = bytearray(RAW)
            raw[generator.randrange(len(raw))] = generator.randrange(256)
            try:
                doc = self.codec.parse(bytes(raw), CONFIG)
            except FormatError:
                continue
            self.assertEqual(self.codec.render(doc, {}, CONFIG), raw)


if __name__ == '__main__':
    main()
