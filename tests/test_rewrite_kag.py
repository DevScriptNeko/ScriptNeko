"""Wholly synthetic KAG fixtures; no game dialogue, code or assets."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError


class KagRewriteTests(unittest.TestCase):
    def setUp(self):
        self.codec = KagScenario()
        self.config = dict(variant='kag-text-v1', encoding='utf-8')

    def parse(self, text, config=None):
        return self.codec.parse(text.encode(), config or self.config)

    def test_preserves_commands_labels_comments_newlines_and_unselected_spans(self):
        raw = b'; own fixture\r\n*begin|Scene\r\n@bg storage="fixture.png"\r\n  Hello [font color="0xffccaa"]world[p]\r\n'
        document = self.codec.parse(raw, self.config)
        self.assertEqual([row.source for row in document.units], ['Hello', 'world'])
        self.assertEqual(self.codec.render(document, {}, self.config), raw)
        key = document.units[0].key
        edited = self.codec.render(document, {key: 'Longer synthetic replacement'}, self.config)
        self.assertEqual(edited, raw.replace(b'Hello', b'Longer synthetic replacement'))
        self.assertEqual([row.key for row in self.codec.parse(edited, self.config).units],
                         [row.key for row in document.units])
        self.assertEqual(self.codec.render(document, {key: 'Hello'}, self.config), raw)

    def test_code_macros_and_ignored_blocks_are_not_dialogue(self):
        source = ('[iscript]\nlet x = data[1] + [2,3];\n[endscript]\n'
                  '@macro name=sample\nInternal macro text [r]\n@endmacro\n'
                  '[ignore]\nHidden text\n[endignore]\nVisible [r]text\n')
        document = self.parse(source)
        self.assertEqual([unit.source for unit in document.units], ['Visible', 'text'])
        result = self.codec.render(document, {document.units[0].key: 'Changed'}, self.config)
        self.assertEqual(result, source.replace('Visible', 'Changed').encode())

    def test_literal_brackets_and_quoted_delimiters_are_lossless(self):
        document = self.parse('[[literal[link text="]"]tail[endlink]\n')
        self.assertEqual([row.source for row in document.units], ['[literal', 'tail'])
        key = document.units[1].key
        output = self.codec.render(document, {key: 'safe [jump target=*x]'}, self.config)
        self.assertIn(b'safe [[jump target=*x]', output)
        self.assertEqual(self.codec.parse(output, self.config).units[1].source, 'safe [jump target=*x]')

    def test_empty_shorter_unicode_and_longer_replacements_keep_other_ids(self):
        document = self.parse('One[r]Two[p]\nThree\n')
        for replacement in ('', 'x', 'żółć 日本語 😀', ('long ' * 500).strip()):
            key = document.units[0].key
            output = self.codec.render(document, {key: replacement}, self.config)
            result = self.codec.parse(output, self.config)
            self.assertEqual([(r.key, r.source) for r in result.units],
                [(r.key, replacement if r.key == key else r.source)
                 for r in document.units if r.key != key or replacement])

    def test_pinned_encoding_bom_and_unrepresentable_text(self):
        for encoding, bom in (('utf-8', b'\xef\xbb\xbf'), ('utf-16-le', b'\xff\xfe'),
                              ('utf-16-be', b'\xfe\xff'), ('cp932', b'')):
            config = self.config | dict(encoding=encoding)
            raw = bom + 'Own fixture[p]\r\n'.encode(encoding)
            document = self.codec.parse(raw, config)
            self.assertEqual(self.codec.render(document, {}, config), raw)
            out = self.codec.render(document, {document.units[0].key: 'Changed'}, config)
            self.assertEqual(out, bom + 'Changed[p]\r\n'.encode(encoding))
        document = self.codec.parse(b'Hello', self.config | dict(encoding='cp932'))
        with self.assertRaises(FormatError):
            self.codec.render(document, {document.units[0].key: '😀'}, self.config | dict(encoding='cp932'))
        with self.assertRaises(FormatError):
            self.codec.parse(b'\xff\xfeA\0', self.config)

    def test_cp932_noncanonical_command_and_unselected_bytes_survive_an_edit(self):
        config = self.config | dict(encoding='cp932')
        # Both FA4A and 8754 decode as the same character in Python CP932.
        # Only the original byte representation is valid evidence of preservation.
        noncanonical = bytes.fromhex('fa4a')
        self.assertNotEqual(noncanonical.decode('cp932').encode('cp932'), noncanonical)
        raw = b'@own value="' + noncanonical + b'"\r\nOwn[r]' + noncanonical + b'[p]\r\nTail\r\n'
        document = self.codec.parse(raw, config)
        output = self.codec.render(document, {document.units[0].key: 'Changed'}, config)
        self.assertEqual(output, raw.replace(b'Own', b'Changed'))
        output = self.codec.render(document, {document.units[-1].key: 'New tail'}, config)
        self.assertEqual(output, raw.replace(b'Tail', b'New tail'))

    def test_commands_newlines_forged_snapshots_and_unknown_variants_rejected(self):
        document = self.parse('Hello\n')
        key = document.units[0].key
        for text in ('@jump target=*x', '*label', ';comment', '\nnew line', '\x00', '\u2028', ' trailing '):
            with self.subTest(text=text), self.assertRaises(FormatError):
                self.codec.render(document, {key: text}, self.config)
        for config in ({}, self.config | {'variant': 'guess'}, self.config | {'extra': True}):
            with self.assertRaises(FormatError):
                self.codec.render(document, {}, config)
        with self.assertRaises(FormatError):
            self.codec.render(replace(document, units=()), {key: 'Changed'}, self.config)
        with self.assertRaises(FormatError):
            self.codec.render(document, {'foreign': 'Changed'}, self.config)
        with self.assertRaises(FormatError):
            self.codec.render(document, {}, self.config | dict(encoding='utf-8-sig'))

    def test_malformed_and_binary_variants_fail_without_guessing(self):
        for raw in (b'[tag', b'[tag x="unterminated]', b'[iscript]\ncode',
                    b'[endmacro]', b'@bad-command', b'\0\x01\x02', b'\xff\xfe\xfe'):
            if raw == b'@bad-command':
                continue  # Unknown command names are retained verbatim, never executed.
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.codec.parse(raw, self.config)

    def test_source_spans_controls_and_nested_blocks_have_independent_limits(self):
        with patch('plugins.vn_kirikiri.scenario.MAX_TEXT', 4), self.assertRaises(FormatError):
            self.parse('Own long span[p]')
        with patch('plugins.vn_kirikiri.scenario.MAX_CONTROLS', 2), self.assertRaises(FormatError):
            self.parse('@own\n[r][p]')
        with patch('plugins.vn_kirikiri.scenario.MAX_BLOCK_DEPTH', 2), self.assertRaises(FormatError):
            self.parse('[ignore][ignore][ignore]\n')

    def test_empty_earlier_spans_keep_later_control_keys_and_escape_injection(self):
        document = self.parse('First[r]Second[font face="Own"]Third[p]\nLast')
        values = {document.units[0].key: '', document.units[1].key: '[jump target=*own]'}
        output = self.codec.render(document, values, self.config)
        expected = [(unit.key, values.get(unit.key, unit.source)) for unit in document.units
                    if values.get(unit.key, unit.source)]
        self.assertEqual([(unit.key, unit.source) for unit in self.codec.parse(output, self.config).units], expected)
        self.assertIn(b'[[jump target=*own]', output)
        self.assertIn(b'[font face="Own"]', output)


if __name__ == '__main__':
    unittest.main()
