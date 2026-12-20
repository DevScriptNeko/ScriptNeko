"""Synthetic fixtures for inert event and ZIP reconstruction."""
from io import BytesIO
import unittest
from zipfile import ZipFile

from plugins.vn_moon_locale.dialogue import MoonDialogue, VARIANT as DVAR, number
from plugins.vn_moon_locale.zip_locale import MoonLocaleZip, VARIANT as ZVAR
from scriptneko.sdk import FormatError, GameAssetError


def typed(tag, content):
    return tag + number(len(content)) + content


def symbol(value):
    return typed(b':', value)


def array(*children):
    return b'[' + number(len(children)) + b''.join(children)


def integer(value):
    return b'i' + number(value)


def message(code, value):
    return (b'o' + symbol(b'RPG::EventCommand') + number(3)
            + symbol(b'@code') + integer(code) + symbol(b'@indent') + integer(0)
            + symbol(b'@parameters') + array(typed(b'"', value)))


def locale(*commands):
    return (b'\x04\x08{' + number(3)
            + symbol(b'map_data_ary') + array(array(*commands))
            + symbol(b'ce_data_ary') + array()
            + symbol(b'items') + array())


class MoonLocaleTest(unittest.TestCase):
    def test_edit_keeps_speaker_controls_and_continuations(self):
        adapter = MoonDialogue()
        config = {'variant': DVAR}
        first = b'\x5cnm[Alice]Hello.\x5c.'
        raw = locale(message(101, first), message(401, b'Welcome.'))
        before = adapter.parse(raw, config)
        self.assertEqual([(u.source, u.speaker) for u in before.units],
                         [('Hello.', 'Alice'), ('Welcome.', 'Alice')])
        self.assertEqual(adapter.render(before, {}, config), raw)
        changed = adapter.render(before, {before.units[0].key: 'Good morning.'}, config)
        self.assertEqual(changed, locale(message(101, b'\x5cnm[Alice]Good morning.\x5c.'), message(401, b'Welcome.')))
        with self.assertRaises(FormatError):
            adapter.render(before, {before.units[0].key: '\\nm[Other]'}, config)

    def test_zip_rebuild_preserves_other_entries(self):
        source, output = BytesIO(), BytesIO()
        with ZipFile(source, 'w') as zip_file:
            zip_file.writestr('lang/', b'')
            zip_file.writestr('lang/pl/lang.rxdata', b'a')
            zip_file.writestr('lang/other', b'b')
            zip_file.comment = b'owned fixture'
        codec = MoonLocaleZip()
        config = {'variant': ZVAR}
        index = codec.inspect(source, config)
        unchanged = BytesIO()
        codec.rebuild(source, index, {}, unchanged, config)
        self.assertEqual(unchanged.getvalue(), source.getvalue())
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b'changed')}, output, config)
        with ZipFile(output) as zip_file:
            self.assertEqual(zip_file.namelist(), ['lang/', 'lang/pl/lang.rxdata', 'lang/other'])
            self.assertEqual(zip_file.comment, b'owned fixture')
            self.assertEqual(zip_file.read('lang/pl/lang.rxdata'), b'changed')
            self.assertEqual(zip_file.read('lang/other'), b'b')

    def test_zip_rejects_unsafe_member_path(self):
        data = BytesIO()
        with ZipFile(data, 'w') as zip_file:
            zip_file.writestr('lang/../other', b'')
        with self.assertRaises(GameAssetError):
            MoonLocaleZip().inspect(data, {'variant': ZVAR})
