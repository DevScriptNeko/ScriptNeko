"""Small MSG compatibility samples and bounded malformed synthetic inputs."""
import codecs
import re
import unittest
from unittest.mock import patch

from scriptneko.formats import msg_format as msg
from scriptneko.formats.contracts import FormatError


# Historical expressions are reference data for short compatibility fixtures.
# They are never applied to growing malformed samples in these tests.
OLD_BLOCK = re.compile(
    r"(?m)^(@[A-Za-z0-9_＿]+)[^\r\n]*(?:\r?\n|\r)(.*?)^\{[^\r\n]*(?:\r?\n|\r)(.*?)^\}", re.S)
OLD_TAGS = re.compile(
    r"<NS>.*?<NE>|<BUSTUP\s+[^>]+>|<VOICE\s+[^>]+>|<REPORT\s+[^>]+>|<LIPSYNC>|<WAIT>", re.I | re.S)


def legacy(content):
    declared = re.findall(r"(?m)^(@[A-Za-z0-9_＿]+)[^\r\n]*", content)
    units, spans = [], {}
    for found in OLD_BLOCK.finditer(content):
        key, body = found[1], found[3]
        if key in spans:
            raise FormatError('duplicate_key', 'Duplicate key', key)
        source = OLD_TAGS.sub('', body).strip()
        if source:
            start = body.find(source)
            if start < 0:
                raise FormatError('msg_controls', 'Interleaved controls', key)
        else:
            wait = re.search(r'<WAIT>', body, re.I)
            start = wait.start() if wait else len(body.rstrip())
        speaker = re.search(r'<NS>(.*?)<NE>', body, re.I | re.S)
        units.append((key, source, speaker[1].strip() if speaker else None))
        spans[key] = (found.start(3) + start, found.start(3) + start + len(source))
    if declared != [unit[0] for unit in units] or (not units and content.strip()):
        raise FormatError('structure', 'Incomplete MSG')
    return units, spans


class MsgSecurityLimitsTests(unittest.TestCase):
    def assert_compatible(self, content):
        self.assertLess(len(content), 1024, 'Historical regex reference must stay small')
        try:
            expected_units, expected_spans = legacy(content)
        except FormatError as expected:
            with self.assertRaises(FormatError) as actual:
                msg.MsgFormat().parse(content.encode(), {})
            self.assertEqual(actual.exception.diagnostic.code, expected.diagnostic.code)
            return
        document = msg.MsgFormat().parse(content.encode(), {})
        self.assertEqual([(unit.key, unit.source, unit.speaker) for unit in document.units], expected_units)
        self.assertEqual(document.state[1], expected_spans)
        self.assertEqual(msg.MsgFormat().render(document, {}, {}), content.encode())

    def test_short_legacy_blocks_keep_units_spans_and_diagnostics(self):
        for content in ('', ' \r\n\t', 'preamble only', '@BAD', '@BAD\n{\nUnclosed',
                        '@A\n{\nHi\n}\n', '@A metadata\r\n#COMMAND\r\n{ options\r\nHi\r\n}suffix',
                        '// preamble\n@＿A_9 tail\n{\nHi\n}\n// suffix',
                        '@A\r{\rHi\r}', '@A\rprelude\n{\rHi\n}',
                        '@A\n{\n@B\nNested header\n}\n',
                        '@A\n@B\n{\nNested prelude\n}\n',
                        '@A\n{\nOne\n}\n@A\n{\nTwo\n}\n',
                        '@A\n{\nOne\n}\n@BAD', '@A\n{\n}\n@B\n{\nTwo\n}\n'):
            with self.subTest(content=content):
                self.assert_compatible(content)

    def test_short_control_syntax_unicode_case_speaker_and_empty_spans_match_legacy(self):
        for body in ('Hello', '<NS>Name<NE><VOICE v1>Hello<WAIT>',
                     '<Nſ> Unicode Name <NE><VOİCE v1>Hello<LİPſYNC>',
                     '<BUSTUP actor><REPORT event>Hello', '<NS>first<NS>second<NE>Hello',
                     '<VOICE <NS>Name<NE>>Hello', '<VOICE >Hello', '<VOICE  >Hello',
                     '<VOICE\nvalue>Hello', '<NS>unclosed<WAIT>', '<NS>unclosed',
                     '<WAIT>   ', '<NS>Name<NE>  ', '\t\n',
                     'Hello<WAIT>world', 'hello<WAIT>world helloworld'):
            with self.subTest(body=body):
                self.assert_compatible('@A\n{\n' + body + '\n}\n')

    def test_bom_crlf_roundtrip_and_ordered_multiple_replacements(self):
        content = '// preamble\r\n@A\r\n{\r\n<NS>Name<NE>Hello<WAIT>\r\n}\r\n@B\r\n{\r\nOther\r\n}\r\n'
        for raw in (content.encode(), codecs.BOM_UTF16_LE + content.encode('utf-16-le')):
            with self.subTest(bom=raw[:3]):
                adapter = msg.MsgFormat()
                document = adapter.parse(raw, {})
                self.assertEqual(adapter.render(document, {}, {}), raw)
                output = adapter.render(document, {'@B': 'Second', '@A': 'Line 1\rLine 2\nLine 3'}, {})
                parsed = adapter.parse(output, {})
                self.assertEqual([unit.source for unit in parsed.units], ['Line 1\r\nLine 2\r\nLine 3', 'Second'])
                self.assertEqual(parsed.units[0].speaker, 'Name')
                self.assertEqual(output.startswith(codecs.BOM_UTF16_LE), raw.startswith(codecs.BOM_UTF16_LE))
        # A Document retains its actual encoding even if a caller supplies a
        # later configuration with a different encoding for render validation.
        with self.subTest(snapshot_encoding='latin-1', later_config='utf-8'):
            adapter = msg.MsgFormat()
            raw = '@A\n{\nCaf\u00e9<WAIT>\n}\n'.encode('latin-1')
            document = adapter.parse(raw, {'encoding': 'latin-1'})
            output = adapter.render(document, {'@A': 'Th\u00e9'}, {'encoding': 'utf-8'})
            self.assertEqual(output, '@A\n{\nTh\u00e9<WAIT>\n}\n'.encode('latin-1'))
            self.assertEqual(adapter.parse(output, {'encoding': 'latin-1'}).units[0].source, 'Th\u00e9')

    def test_growing_missing_closing_blocks_reject_structure(self):
        for count in (128, 256, 4096):
            payload = ''.join(f'@KEY{index}\n{{\ntext\n' for index in range(count)).encode()
            with self.subTest(count=count), self.assertRaises(FormatError) as caught:
                msg.MsgFormat().parse(payload, {})
            self.assertEqual(caught.exception.diagnostic.code, 'structure')

    def test_many_missing_name_ends_remain_literal_dialogue(self):
        body = '<NS>x' * 8192
        document = msg.MsgFormat().parse(('@A\n{\n' + body + '\n}\n').encode(), {})
        self.assertEqual(document.units[0].source, body)
        self.assertIsNone(document.units[0].speaker)

    def test_equal_speaker_and_dialogue_text_render_changes_only_dialogue(self):
        raw = b'@A\n{\n<NS>Hello<NE>Hello<WAIT>\n}\n'
        adapter = msg.MsgFormat()
        document = adapter.parse(raw, {})
        self.assertEqual(adapter.render(document, {'@A': 'Changed'}, {}),
                         b'@A\n{\n<NS>Hello<NE>Changed<WAIT>\n}\n')
        self.assertEqual(document.units[0].speaker, 'Hello')

    def test_speaker_collision_cannot_hide_interleaved_controls(self):
        with self.assertRaises(FormatError) as caught:
            msg.MsgFormat().parse(b'@A\n{\n<NS>HelloWorld<NE>Hello<WAIT>World\n}\n', {})
        self.assertEqual(caught.exception.diagnostic.code, 'msg_controls')

    def test_empty_dialogue_does_not_insert_inside_speaker_control(self):
        adapter = msg.MsgFormat()
        document = adapter.parse(b'@A\n{\n<NS><WAIT><NE>\n}\n', {})
        self.assertEqual(adapter.render(document, {'@A': 'Changed'}, {}),
                         b'@A\n{\n<NS><WAIT><NE>Changed\n}\n')
        document = adapter.parse(b'@A\n{\n<NS><WAIT><NE><WAIT>\n}\n', {})
        self.assertEqual(adapter.render(document, {'@A': 'Changed'}, {}),
                         b'@A\n{\n<NS><WAIT><NE>Changed<WAIT>\n}\n')

    def test_byte_budget_rejects_before_text_decoding(self):
        with patch.object(msg, 'MAX_DOCUMENT_BYTES', 8), \
                patch.object(msg.Text, 'decode', side_effect=AssertionError('Decode must not run')), \
                self.assertRaises(FormatError) as caught:
            msg.MsgFormat().parse(b'012345678', {})
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_declared_key_budget_rejects_incomplete_input_before_units(self):
        with patch.object(msg, 'MAX_DOCUMENT_UNITS', 2), \
                patch.object(msg, 'Unit', side_effect=AssertionError('Unit must not be allocated')), \
                self.assertRaises(FormatError) as caught:
            msg.MsgFormat().parse(b'@A\n{\n@B\n{\n@C\n{\n', {})
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_visible_source_budget_rejects_before_unit_allocation(self):
        with patch.object(msg, 'MAX_UNIT_CHARACTERS', 3), \
                patch.object(msg, 'Unit', side_effect=AssertionError('Unit must not be allocated')), \
                self.assertRaises(FormatError) as caught:
            msg.MsgFormat().parse(b'@A\n{\nHello\n}\n', {})
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_control_budget_includes_unmatched_tokens_and_is_shared_across_blocks(self):
        for payload in (b'@A\n{\n<NS><NS><NS>text\n}\n',
                        b'@A\n{\n<WAIT>\n}\n@B\n{\n<WAIT>\n}\n@C\n{\n<WAIT>\n}\n'):
            with self.subTest(payload=payload), patch.object(msg, 'MAX_MSG_CONTROL_TOKENS', 2), \
                    self.assertRaises(FormatError) as caught:
                msg.MsgFormat().parse(payload, {})
            self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_leading_and_final_whitespace_do_not_consume_visible_source_budget(self):
        with patch.object(msg, 'MAX_UNIT_CHARACTERS', 3):
            body = ' ' * 4096 + '<WAIT>abc' + (' \t<WAIT>' * 4096)
            document = msg.MsgFormat().parse(('@A\n{\n' + body + '\n}\n').encode(), {})
            self.assertEqual(document.units[0].source, 'abc')

    def test_internal_whitespace_consumes_visible_source_budget(self):
        with patch.object(msg, 'MAX_UNIT_CHARACTERS', 3), self.assertRaises(FormatError) as caught:
            msg.MsgFormat().parse(b'@A\n{\na <WAIT> b\n}\n', {})
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_render_rejects_line_prefix_delimiters_and_headers_after_newline_normalization(self):
        adapter = msg.MsgFormat()
        document = adapter.parse(b'@A\r\n{\r\nHello\r\n}\r\n', {})
        for value in ('}suffix', '{suffix', '@NEW\ntext', '@＿KEY',
                      'text\n}suffix', 'text\r\n{suffix', 'text\r@NEW\rmore',
                      ' \t}\t ', '<VOİCE x>text', '<NS>Name<NE>text'):
            with self.subTest(value=value), self.assertRaises(FormatError) as caught:
                adapter.render(document, {'@A': value}, {})
            self.assertEqual(caught.exception.diagnostic.code, 'msg_controls')
        for value in ('inline @NEW and }suffix', '<NS>unclosed', '@-literal'):
            with self.subTest(literal=value):
                output = adapter.render(document, {'@A': value}, {})
                self.assertEqual(adapter.parse(output, {}).units[0].source, value)

    def test_incomplete_translation_controls_cannot_complete_across_preserved_edge_tags(self):
        adapter = msg.MsgFormat()
        for raw, value in ((b'@A\n{\nHello<NS>Name<NE>\n}\n', '<NS>unclosed'),
                           (b'@A\n{\nHello<WAIT>\n}\n', '<VOICE actor')):
            with self.subTest(raw=raw, value=value):
                document = adapter.parse(raw, {})
                with self.assertRaises(FormatError) as caught:
                    adapter.render(document, {'@A': value}, {})
                self.assertEqual(caught.exception.diagnostic.code, 'msg_controls')


if __name__ == '__main__':
    unittest.main()
