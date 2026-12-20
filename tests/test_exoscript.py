# SPDX-License-Identifier: GPL-3.0-only
"""Fictitious Exoscript streams and data. Nothing from a game installation."""
from io import BytesIO
from pathlib import Path
from struct import pack
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins/engines'))
try:
    from vn_exoscript import story, package, tables, wire
finally:
    sys.path.pop(0)
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext


def integer(i):
    return pack('<I', i)


def label(s):
    if s is None:
        return b'\x00'
    return b'\x01' + wire.encode(s)


def setting(actor):
    return b'\x01' + integer(11) + integer(1) + label(None) * 2 + bytes(5) + label(actor) + bytes(3)


def branch(button, body, actor=None, sub=()):
    ops = integer(0) if actor is None else integer(1) + setting(actor)
    return (label(None) + integer(0) + label(button) + label(body)
            + integer(0) + ops + integer(len(sub)) + b''.join(sub))


def binary(body, button, actor='guide'):
    choices = (branch(button, None), branch('...', body, actor))
    return integer(1) + label('sample') * 2 + branch(None, body, actor, choices) + label(None)


def source(body, button):
    return ('\ufeff=== sample\r\n~set speaker = guide\r\n'
            '/* ignore */\r\n' + body + ' // keep\r\n* ' + button + '\r\n~set speaker = guide\r\n').encode()


class NativeTest(unittest.TestCase):
    def setUp(self):
        self.body = 'Hello [name]!'
        self.button = 'Go'
        self.left = source(self.body, self.button)
        self.right = binary(self.body, self.button)
        self.raw = story.pair(self.left, self.right)
        self.options = {'script': 'sample'}
        self.name = story.PREFIX + 'Stories/sample.exo'
        self.ctx = NativePackageContext('en', 'pl')
        self.form = story.Story()
        self.codec = package.ScriptPair()
        self.enterContext(patch.dict(story.SHAPES, {'sample': '0100010000000000'}))
        self.enterContext(patch.dict(story.MIRRORS, {'sample': {3: 0}}))

    def test_micro_pair_and_expanded_copy(self):
        parsed = self.form.parse(self.raw, self.options)
        self.assertEqual([u.speaker for u in parsed.units], ['guide', None])
        self.assertEqual(self.form.render(parsed, {}, self.options), self.raw)
        translated = 'Ł' * 144 + ' [name]'
        update = dict(zip([u.key for u in parsed.units], [translated, 'Wróć']))
        edited = self.form.render(parsed, update, self.options)
        self.assertEqual(story.split(edited), (source(translated, 'Wróć'), binary(translated, 'Wróć')))
        fresh = self.form.parse(edited, self.options)
        self.assertEqual([u.speaker for u in fresh.units], ['guide', None])

    def test_invalid_cache_and_labels(self):
        for right in [self.right + b'!', self.right[:-1], binary(self.body, self.button, 'other'),
                      binary('different', self.button), integer(9000), self.right[:4] + b'\x02' + self.right[5:]]:
            with self.assertRaises(FormatError):
                self.form.parse(story.pair(self.left, right), self.options)
        with self.assertRaises(FormatError):
            self.form.parse(self.raw, {'script': '../sample'})

    def test_reject_grammar_changes(self):
        parsed = self.form.parse(self.raw, self.options)
        for value in ('Delete', '~set speaker = u [name]', 'Oops // [name]', 'Test\r[name]', '[name] >\n', '* Start [name]'):
            with self.assertRaises(FormatError):
                self.form.render(parsed, {parsed.units[0].key: value}, self.options)

    def test_package_rebuild_rechecks_entire_original(self):
        src = {self.name: BytesIO(self.left), self.name+'c': BytesIO(self.right)}
        index = self.codec.inspect(src, self.options, context=self.ctx)
        output = {k: BytesIO() for k in src}
        edits = story.pair(source('Hej [name]', 'Idź'), binary('Hej [name]', 'Idź'))
        self.codec.rebuild(src, index, {'story': BytesIO(edits)}, output, self.options, context=self.ctx)
        self.assertEqual(tuple(f.getvalue() for f in output.values()), story.split(edits))
        corrupt = edits.replace(b'ignore', b'forged')
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(src, index, {'story': BytesIO(corrupt)}, {k: BytesIO() for k in src}, self.options, context=self.ctx)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(src, self.options, context=NativePackageContext('de','en'))
        src[self.name] = BytesIO(self.left + b' ')
        with self.assertRaises(GameAssetError):
            self.codec.read_member(src, index, 'story', BytesIO(), self.options, context=self.ctx)

    def test_data_preserves_columns_and_parameters(self):
        data = b'ID\tEN\tNotes\r\nrow\tText {0}\tinternal\r\n\tExtra\t\r\n'
        cfg = {'table': 'localization'}
        form = tables.Table()
        parsed = form.parse(data, cfg)
        self.assertEqual(len(parsed.units), 1)
        key = parsed.units[0].key
        self.assertEqual(form.render(parsed, {key: 'Nowe {0}'}, cfg), data.replace(b'Text', b'Nowe'))
        for value in ['Lost', 'Lost {1}', 'A\tB {0}', 'Line\n{0}']:
            with self.assertRaises(FormatError):
                form.render(parsed, {key: value}, cfg)
