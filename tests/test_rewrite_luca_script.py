"""Owned native SCRIPT fixtures only; no game source, VM, network or assets."""
from dataclasses import replace
import random
import struct
import unittest
from unittest.mock import patch

from plugins.vn_luca.script import LucaScript, VARIANT
from scriptneko.sdk import Cancellation, FormatError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT, 'language': 'en'}


def string(text, encoding='utf-16-le', *, empty_term=True):
    raw = text.encode(encoding)
    count = len(raw) // 2 if encoding == 'utf-16-le' else (-len(raw)) & 65535
    terminator = bytes(2 if encoding == 'utf-16-le' else 1) if text or empty_term else b''
    return struct.pack('<H', count) + raw + terminator


def record(opcode, params=b'', flag=0, *, align=0):
    fixed = {0: b'', 1: b'\x17\x28', 3: b'\x17\x28\x39\x4a'}[flag]
    length = 4 + len(fixed) + len(params)
    return struct.pack('<HBB', length, opcode, flag) + fixed + params + (bytes([align]) if length & 1 else b'')


def message(jp='Owned', en='Owned', cn='Owned', *, flag=3, tail=b'\x7e'):
    texts = string(jp)
    if jp:
        texts += string(en, 'utf-8') + string(cn)
    return record(36, b'\x23\x01' + texts + tail, flag)


class LucaScriptTests(unittest.TestCase):
    def setUp(self):
        self.codec = LucaScript()
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No requests')))

    def test_native_multilingual_fields_noop_and_shared_dialog(self):
        raw = (record(26) + message()
               + record(40, bytes(8) + string('Choice') + string('Choice') + string('Choice') + b'TAIL', 1)
               + record(43, bytes(3) + string('Log') + string('Log') + string('Log') + b'\x35')
               + record(29, string('owned_file', 'utf-8') + bytes(2) + string('Variable') * 3)
               + record(126, bytes(4) + string('Shared')) + record(25))
        document = self.codec.parse(raw, CONFIG)
        self.assertEqual([unit.source for unit in document.units], ['Owned', 'Choice', 'Log', 'Variable', 'Shared'])
        self.assertTrue(all(unit.speaker is None for unit in document.units))
        self.assertEqual([unit.order for unit in document.units], [1, 2, 3, 4, 5])
        self.assertEqual(self.codec.render(document, {}, CONFIG), raw)
        self.assertEqual(self.codec.render(document, {u.key: u.source for u in document.units}, CONFIG), raw)
        self.assertTrue(all('/en' in unit.key or '/shared' in unit.key for unit in document.units))

    def test_fixed_encoded_width_edit_preserves_every_unselected_byte(self):
        raw = message(en='Owned') + record(15, struct.pack('<I', 0), 1) + message(en='Later', flag=1)
        document = self.codec.parse(raw, CONFIG)
        key = document.units[0].key
        result = self.codec.render(document, {key: 'Nowe!'}, CONFIG)
        span = document.state.spans[0]
        self.assertEqual(result, raw[:span.start] + b'Nowe!' + raw[span.end:])
        self.assertEqual(len(result), len(raw))
        rebuilt = self.codec.parse(result, CONFIG)
        self.assertEqual(rebuilt.units[1:], document.units[1:])
        self.assertEqual([(s.start, s.end) for s in rebuilt.state.spans], [(s.start, s.end) for s in document.state.spans])

    def test_utf16_code_units_and_language_selection(self):
        raw = message(jp='Owned', en='Other', cn='Owned')
        for language in ('jp', 'cn'):
            config = {**CONFIG, 'language': language}
            document = self.codec.parse(raw, config)
            result = self.codec.render(document, {document.units[0].key: 'Żółć!'}, config)
            self.assertEqual(self.codec.parse(result, config).units[0].source, 'Żółć!')
            self.assertEqual(len(result), len(raw))
            self.assertEqual(self.codec.parse(result, CONFIG).units[0].source, 'Other')
        config = {**CONFIG, 'language': 'jp'}
        document = self.codec.parse(message(jp='😀'), config)
        result = self.codec.render(document, {document.units[0].key: 'AB'}, config)
        self.assertEqual(self.codec.parse(result, config).units[0].source, 'AB')

    def test_growth_shrink_and_explicit_empty_need_relocation(self):
        raw = message()
        document = self.codec.parse(raw, CONFIG)
        for target in ('', 'X', 'Owned longer text', 'Żółć!'):
            with self.subTest(target=target), self.assertRaises(FormatError) as caught:
                self.codec.render(document, {document.units[0].key: target}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'relocation_required')
        self.assertEqual(self.codec.render(document, {}, CONFIG), raw)

    def test_inline_controls_readable_but_opaque_and_no_insertion(self):
        raw = message(en='Own$d') + message(en='Owned')
        document = self.codec.parse(raw, CONFIG)
        first, second = document.units
        self.assertEqual(first.source, 'Own$d')
        self.assertIn(('unsupported_control', first.key), [(d.code, d.location) for d in document.diagnostics])
        self.assertEqual(self.codec.render(document, {first.key: first.source}, CONFIG), raw)
        for key, target in ((first.key, 'Other'), (second.key, 'Own$d'), (second.key, 'Ow[n]'),
                            (second.key, '<new>'), (second.key, 'Ow\x00ed'), (second.key, 'Ow\ned')):
            with self.subTest(key=key, target=target), self.assertRaises(FormatError) as caught:
                self.codec.render(document, {key: target}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'unsupported_control')

    def test_select_unknown_controls_not_treated_as_free_dialogue(self):
        raw = record(40, bytes(8) + string('A$dB') * 3 + bytes(4))
        document = self.codec.parse(raw, CONFIG)
        with self.assertRaises(FormatError) as caught:
            self.codec.render(document, {document.units[0].key: 'ABCD'}, CONFIG)
        self.assertEqual(caught.exception.diagnostic.code, 'unsupported_control')

    def test_native_empty_and_opaque_records_keep_later_stable_keys(self):
        empty = message(jp='')
        no_text_variable = record(29, string('owned', 'utf-8') + bytes(2) + bytes(6))
        raw = empty + no_text_variable + record(101, b'opaque bytes', 1) + message()
        document = self.codec.parse(raw, CONFIG)
        self.assertEqual(len(document.units), 1)
        self.assertEqual(document.units[0].key, 'record-000003/op-036/en')
        self.assertEqual(self.codec.render(document, {document.units[0].key: 'Nowe!'}, CONFIG)[:len(empty) + len(no_text_variable)], empty + no_text_variable)
        config = {**CONFIG, 'language': 'jp'}
        jp_document = self.codec.parse(raw, config)
        self.assertIn('empty_field', [diagnostic.code for diagnostic in jp_document.diagnostics])
        self.assertEqual(len(jp_document.units), 1)

    def test_two_field_log_exception_is_opaque_without_guessed_language_mapping(self):
        opaque = record(43, bytes(3) + string('First') + string('Second') + b'\x7e')
        raw = opaque + message()
        for language in ('jp', 'en', 'cn'):
            config = {**CONFIG, 'language': language}
            document = self.codec.parse(raw, config)
            self.assertEqual(len(document.units), 1)
            self.assertEqual(document.units[0].key, f'record-000001/op-036/{language}')
            self.assertIn('unsupported_text_layout', [d.code for d in document.diagnostics])
            self.assertEqual(self.codec.render(document, {}, config), raw)
            result = self.codec.render(document, {document.units[0].key: 'Other'}, config)
            self.assertEqual(result[:len(opaque)], opaque)

    def test_zero_length_utf8_with_or_without_terminator_is_omitted(self):
        for empty_term in (False, True):
            # Prefix of the following five-code-unit CN value is nonzero,
            # so both primary-source empty representations are unambiguous.
            params = bytes(2) + string('Owned') + string('', 'utf-8', empty_term=empty_term) + string('Owned')
            raw = record(36, params, 3) + message()
            document = self.codec.parse(raw, CONFIG)
            self.assertEqual(len(document.units), 1)
            self.assertEqual(document.units[0].key, 'record-000001/op-036/en')
            self.assertIn('empty_field', [d.code for d in document.diagnostics])
            self.assertEqual(self.codec.render(document, {}, CONFIG), raw)
            config = {**CONFIG, 'language': 'cn'}
            self.assertEqual(len(self.codec.parse(raw, config).units), 2)

    def test_malformed_text_is_opaque_with_diagnostic_and_stable_later_key(self):
        malformed = record(36, bytes(2) + b'\x01\x00\x00\xd8\x00\x00', 3)
        raw = malformed + message()
        document = self.codec.parse(raw, CONFIG)
        self.assertEqual(len(document.units), 1)
        self.assertEqual(document.units[0].key, 'record-000001/op-036/en')
        self.assertIn('unsupported_text_layout', [d.code for d in document.diagnostics])
        self.assertEqual(self.codec.render(document, {}, CONFIG), raw)
        bad_terminator = message()[:-3] + b'\x7f\x7f\x7f'
        # Corrupt the selected language length rather than interpreting it as
        # a fallback NUL string or reading through the next native record.
        source = self.codec.parse(message(), CONFIG)
        damaged = bytearray(message())
        struct.pack_into('<H', damaged, source.state.spans[0].start - 2, 1)
        projected = self.codec.parse(bytes(damaged) + message(), CONFIG)
        self.assertEqual(len(projected.units), 1)
        self.assertEqual(projected.units[0].key, 'record-000001/op-036/en')
        self.assertEqual(self.codec.render(self.codec.parse(bad_terminator, CONFIG), {}, CONFIG), bad_terminator)

    def test_strict_framing_flags_and_config(self):
        for raw in (b'', b'\0' * 4, b'\x03\0\0\0', record(25) + b'\0',
                    b'\x04\0\x19\x02', b'\x04\0\xff\0', record(36, b'x')[:-1]):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.codec.parse(raw, CONFIG)
        for config in ({}, {'variant': VARIANT}, {**CONFIG, 'extra': True}, {**CONFIG, 'language': 'auto'},
                       {**CONFIG, 'language': True}, {**CONFIG, 'variant': 'old-guessed'}):
            with self.subTest(config=config), self.assertRaises(FormatError):
                self.codec.parse(message(), config)

    def test_snapshot_reparsed_and_private_derived_types_strict(self):
        document = self.codec.parse(message(), CONFIG)
        span = document.state.spans[0]
        for forged in (replace(document, api_version=True),
                       replace(document, state=replace(document.state, record_count=1.0)),
                       replace(document, state=replace(document.state, spans=(replace(span, start=float(span.start)),))),
                       replace(document, state=replace(document.state, spans=(replace(span, start=span.start + 1),))),
                       replace(document, units=(replace(document.units[0], order=0.0),)),
                       replace(document, format_id='other:format')):
            with self.subTest(forged=forged), self.assertRaises(FormatError) as caught:
                self.codec.render(forged, {}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'snapshot')
        with self.assertRaises(FormatError):
            self.codec.render(document, {}, {**CONFIG, 'language': 'cn'})

    def test_unknown_keys_types_limits_and_nonunicode(self):
        document = self.codec.parse(message(), CONFIG)
        for translations in ({'not-a-key': 'Owned'}, {1: 'Owned'}, {document.units[0].key: b'Owned'}, []):
            with self.subTest(translations=translations), self.assertRaises(FormatError):
                self.codec.render(document, translations, CONFIG)
        for target in ('\ud800', '\udfff', '\u200b' * 5, 'x' * 65536):
            with self.subTest(target_length=len(target)), self.assertRaises(FormatError):
                self.codec.render(document, {document.units[0].key: target}, CONFIG)
        with patch('plugins.vn_luca.script.MAX_BYTES', 4), self.assertRaises(FormatError):
            self.codec.parse(message(), CONFIG)
        with patch('plugins.vn_luca.script.MAX_RECORDS', 1), self.assertRaises(FormatError):
            self.codec.parse(record(25) * 2, CONFIG)

    def test_cancellation_parse_render(self):
        cancelled = [False]
        cancellation = Cancellation(lambda: cancelled[0])
        codec = LucaScript(cancellation)
        document = codec.parse(message(), CONFIG)
        cancelled[0] = True
        for operation in (lambda: codec.parse(message(), CONFIG), lambda: codec.render(document, {}, CONFIG)):
            with self.assertRaises(PluginError) as caught:
                operation()
            self.assertEqual(caught.exception.code, 'cancelled')

    def test_sdk_harness_owned_fixture(self):
        context = PluginContext('vn_luca')
        context.register_format(self.codec)
        raw = message() + record(25)
        key = self.codec.parse(raw, CONFIG).units[0].key
        result = exercise(context, formats=[(self.codec.format_id, raw, CONFIG, {key: 'Nowe!'})])
        self.assertEqual(self.codec.parse(result[0], CONFIG).units[0].source, 'Nowe!')

    def test_owned_mutation_fuzz_stays_bounded_and_structured(self):
        generator = random.Random(0x51c7)
        seed = message() + record(25)
        for _ in range(250):
            raw = bytearray(seed)
            for _ in range(generator.randrange(1, 4)):
                raw[generator.randrange(len(raw))] = generator.randrange(256)
            try:
                document = self.codec.parse(bytes(raw), CONFIG)
            except FormatError:
                continue
            self.assertEqual(self.codec.render(document, {}, CONFIG), bytes(raw))


if __name__ == '__main__':
    unittest.main()
