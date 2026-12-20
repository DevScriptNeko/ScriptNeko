"""Owned source fixtures only, independent from game/runtime scripts."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from plugins.vn_mgscript.scenario import MGScriptSource
from scriptneko.sdk import FormatError


class MGScriptSourceTests(unittest.TestCase):
    def setUp(self):
        self.codec = MGScriptSource()
        self.config = dict(variant='outputline-source-v1', language='en')

    def parse(self, text, config=None):
        return self.codec.parse(text.encode(), config or self.config)

    def test_only_selected_dialogue_argument_changes(self):
        text = '// synthetic source\r\nvoid main() {\r\n\tOutputLine(NULL, "日本語", "Speaker", "Own fixture", Line_Normal);\r\n}\r\n'
        document = self.parse(text)
        self.assertEqual([(u.source, u.speaker) for u in document.units], [('Own fixture', 'Speaker')])
        self.assertEqual(self.codec.render(document, {}, self.config), text.encode())
        result = self.codec.render(document, {document.units[0].key: 'Żółć 日本語'}, self.config)
        self.assertEqual(result, text.replace('Own fixture', 'Żółć 日本語').encode())

    def test_two_language_fields_nulls_and_all_calls(self):
        text = ('OutputLine("Actor JP", "日本語", "Actor EN", "English", Line_Normal);\n'
                'OutputLineAll(NULL, "Shared English", Line_ContinueAfterTyping);\n'
                'OutputLineAll("共有", NULL, Line_Normal);\n')
        english, japanese = self.parse(text), self.parse(text, self.config | dict(language='ja'))
        self.assertEqual([u.source for u in english.units], ['English', 'Shared English'])
        self.assertEqual([u.source for u in japanese.units], ['日本語', '共有'])
        self.assertEqual([u.speaker for u in english.units], ['Actor EN', None])
        self.assertEqual([u.key for u in japanese.units], ['call-1', 'call-3'])

    def test_comments_strings_and_other_functions_are_not_dialogue(self):
        text = ('// OutputLine(NULL,"bad",NULL,"bad",0);\n'
                '/* OutputLineAll("bad","bad",0); */\n'
                'Other("OutputLine(NULL, bad)");\n'
                'OutputLine(NULL, "JP", NULL, "good", GetFlag((1 + 2)));\n')
        self.assertEqual([u.source for u in self.parse(text).units], ['good'])

    def test_bare_cr_line_comment_does_not_hide_later_dialogue(self):
        text = '// Own comment\rOutputLineAll(NULL,"Own text",0);\r'
        document = self.parse(text)
        self.assertEqual([unit.source for unit in document.units], ['Own text'])
        self.assertEqual(self.codec.render(document, {'call-1': 'Changed'}, self.config),
                         text.replace('Own text', 'Changed').encode())

    def test_unselected_expressions_retained_with_diagnostic(self):
        text = 'OutputLine(NULL, "JP", NULL, prefix + suffix, 0);\nOutputLineAll(NULL,"yes",0);'
        document = self.parse(text)
        self.assertEqual([u.source for u in document.units], ['yes'])
        self.assertEqual(document.diagnostics[0].code, 'dynamic_text')
        result = self.codec.render(document, {'call-2': 'changed'}, self.config)
        self.assertIn(b'prefix + suffix', result)

    def test_empty_short_long_and_multiline_literals_are_safe(self):
        document = self.parse('OutputLineAll(NULL,"first",0);\nOutputLineAll(NULL,"second",0);')
        for replacement in ('', 'x', 'long ' * 1000, 'new\nline\t"quoted"\\safe', '" ); Unsafe(); //'):
            output = self.codec.render(document, {'call-1': replacement}, self.config)
            parsed = self.codec.parse(output, self.config)
            expected = [('call-1', replacement), ('call-2', 'second')] if replacement else [('call-2', 'second')]
            self.assertEqual([(u.key, u.source) for u in parsed.units], expected)
            self.assertEqual(output.count(b'OutputLineAll'), 2)

    def test_bom_and_noop_equal_replacements(self):
        raw = b'\xef\xbb\xbfOutputLineAll(NULL,"fixture",0);\r\n'
        document = self.codec.parse(raw, self.config)
        self.assertEqual(self.codec.render(document, {'call-1': 'fixture'}, self.config), raw)
        self.assertTrue(self.codec.render(document, {'call-1': 'changed'}, self.config).startswith(b'\xef\xbb\xbf'))

    def test_wrong_dialects_and_malformed_sources_fail(self):
        for text in ('OutputLine("wrong",0);', 'OutputLineAll(NULL,"bad\nline",0);',
                     'OutputLineAll(NULL,"bad",0;', '/*unterminated', '"unfinished'):
            with self.subTest(text=text), self.assertRaises(FormatError):
                self.parse(text)
        with self.assertRaises(FormatError):
            self.codec.parse(b'\0MGcompiled', self.config)
        with self.assertRaises(FormatError):
            self.codec.parse(b'\xff\xfeA\0', self.config)
        with self.assertRaises(FormatError):
            self.codec.parse(b'', self.config | dict(language='guess'))

    def test_forged_snapshot_unknown_key_language_and_unicode_are_checked(self):
        document = self.parse('OutputLineAll(NULL,"fixture",0);')
        for values in ({'foreign': 'x'}, {'call-1': '\ud800'}, {'call-1': '\x01'}):
            with self.assertRaises(FormatError):
                self.codec.render(document, values, self.config)
        with self.assertRaises(FormatError):
            self.codec.render(replace(document, units=()), {'call-1': 'x'}, self.config)
        with self.assertRaises(FormatError):
            self.codec.render(document, {}, self.config | dict(language='ja'))

    def test_literal_and_token_budgets_and_invalid_unicode_source(self):
        with patch('plugins.vn_mgscript.scenario.MAX_TEXT', 4), self.assertRaises(FormatError):
            self.parse('OutputLineAll(NULL,"Own long literal",0);')
        with patch('plugins.vn_mgscript.scenario.MAX_TOKENS', 3), self.assertRaises(FormatError):
            self.parse('Own Other More Tokens;')
        with self.assertRaises(FormatError):
            self.parse('OutputLineAll(NULL,"\\ud800",0);')

    def test_control_injection_stays_in_one_literal_with_later_keys_and_commands_intact(self):
        document = self.parse('OutputLineAll(NULL,"First",Own());\r\nOutputLineAll(NULL,"Second",Next());')
        injected = '\\" ); /* Own */ OutputLineAll(NULL,"injected",0); //'
        output = self.codec.render(document, {'call-1': injected, 'call-2': ''}, self.config)
        parsed = self.codec.parse(output, self.config)
        self.assertEqual([(unit.key, unit.source) for unit in parsed.units], [('call-1', injected)])
        self.assertTrue(output.endswith(b'OutputLineAll(NULL,"",Next());'))
        self.assertIn(b',Own());\r\n', output)


if __name__ == '__main__':
    unittest.main()
