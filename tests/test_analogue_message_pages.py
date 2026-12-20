"""Owned protocol-2 fixtures for the Analogue message adapter."""
from collections.abc import Mapping
from dataclasses import replace
import unittest
import zlib

from plugins.vn_renpy_container.analogue_message_pages import AnalogueMessagePages
from tests.renpy_fixtures import Object, Raw, unicode_text, wire_value
from scriptneko.sdk import FormatError


EN = {'variant': 'analogue-message-en-v1'}
KO = {'variant': 'analogue-translation-ko-v1'}
FIRST = 'message "1-A" "An owned title" "Author" "Day 1" "First {i}phrase{/i}.""{image=owned.png}"'
TRAILER = bytes(range(16))


def fixture(*lines, filename='game/block1.rpy', label='block1', parsed=None, locked=False):
    nodes = [Object('UserStatement', (None, {b'name': ('owned', 0, i), b'filename': filename,
             b'linenumber': i, b'line': text, b'next': None, b'parsed': parsed, b'block': []}))
             for i, text in enumerate(lines, 1)]
    root = Object('Label', (None, {b'name': label, b'block': nodes}))
    key = b'locked' if locked else b'unlocked'
    return zlib.compress(b'\x80\x02' + wire_value(({b'version': 5003000, b'key': key}, [root])) + b'.') + TRAILER


class IncorrectTargetCount(Mapping):
    def __len__(self):
        return 0

    def __iter__(self):
        return iter(('1-A:title',))

    def __getitem__(self, key):
        return 'Different title'


class MessageBoundary(unittest.TestCase):
    def setUp(self):
        self.codec = AnalogueMessagePages()

    def test_edit_keeps_metadata_pages_controls_and_trailer(self):
        original = fixture(FIRST)
        document = self.codec.parse(original, EN)
        self.assertEqual([(unit.key, unit.speaker) for unit in document.units],
                         [('1-A:title', None), ('1-A:page-01', 'Author')])
        self.assertEqual(document.state[1], ('1-A:page-02',))
        self.assertEqual(self.codec.render(document, {}, EN), original)
        text = 'New  {i}"phrase"{/i}.\nLine.\tEnd.'
        output = self.codec.render(document, {'1-A:page-01': text}, EN)
        self.assertEqual(output[-16:], TRAILER)
        fresh = self.codec.parse(output, EN)
        self.assertEqual(fresh.units[1].source, text)
        self.assertEqual((fresh.state[0][0].creator, fresh.state[0][0].date, fresh.state[0][0].page_count),
                         ('Author', 'Day 1', 2))
        self.assertIn('"{image=owned.png}"', fresh.state[0][0].source)

    def test_render_rejects_unknown_keys_nonplain_targets_and_forged_snapshot(self):
        document = self.codec.parse(fixture(FIRST), EN)
        for translations in ({'1-A:page-02': 'blocked'}, {'1-A:author': 'changed'},
                             {'1-A:page-01': 'Lost original text controls'},
                             {'1-A:title': type('Subtitle', (str,), {})('Subclass')}, IncorrectTargetCount()):
            with self.subTest(translations=translations), self.assertRaises(FormatError):
                self.codec.render(document, translations, EN)
        forged = replace(document, units=(replace(document.units[0], speaker='Changed'), document.units[1]))
        with self.assertRaises(FormatError):
            self.codec.render(forged, {}, EN)

    def test_limits_and_rejected_ast_never_become_message_documents(self):
        alias = Raw(unicode_text(FIRST) + b'q\x01')
        native_cases = (fixture(FIRST, FIRST), fixture(FIRST, parsed=('old',)), fixture(FIRST, locked=True),
                        fixture(FIRST, label='block2'), fixture(FIRST.replace('1-A', '2-A')),
                        fixture(FIRST.replace('An owned title', 'x' * 8193)),
                        fixture(FIRST + '"page"' * 16), fixture(alias, Raw(b'h\x01')),
                        zlib.compress(b'x' * (2 * 1024 * 1024 + 1)) + TRAILER, fixture(FIRST)[:-1])
        for record in native_cases:
            with self.subTest(size=len(record)), self.assertRaises(FormatError):
                self.codec.parse(record, EN)

    def test_language_is_explicit_and_frozen(self):
        native = 'tl_message "1-A" "korean" "소유 제목" "저자" "날짜" "내용"'
        original = fixture(native, filename='game/block1_kr.rpy', label='block1_kr')
        document = self.codec.parse(original, KO)
        output = self.codec.render(document, {'1-A:title': '새로운 제목'}, KO)
        self.assertEqual(self.codec.parse(output, KO).state[0][0].language, 'korean')
        with self.assertRaises(FormatError):
            self.codec.parse(original, EN)
        with self.assertRaises(FormatError):
            self.codec.parse(fixture(native.replace('korean', 'english'), filename='game/block1_kr.rpy',
                                     label='block1_kr'), KO)


if __name__ == '__main__':
    unittest.main()
