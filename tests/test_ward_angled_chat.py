# SPDX-License-Identifier: GPL-3.0-only
"""Generated bilingual dictionary with inert control sequences, no game text."""
import json
from struct import pack
from unittest import TestCase

from plugins.vn_unity_container import grasshopper_message as gh, ward_angled_chat as ward
from scriptneko.sdk import FormatError, GameAssetError
from types import SimpleNamespace
from unittest.mock import patch


def fixture():
    name = b'TestStub'
    prefix = pack('<I', len(name)) + name
    labels = {'roles': {'P05_EV01_001': dict.fromkeys(gh.FIELDS, 'Atlas')},
              'compound': {'P05_EV01_002': dict.fromkeys(gh.FIELDS, ['Blue', 'Red'])}}
    enclosed = {'P05_EV01_003': dict.fromkeys(gh.FIELDS,
                {'metadata': 0, 'labels': gh.enclosed_token(['Gold'])})}
    config = {'base': {'base': dict(ward.TABLE, native_prefix=prefix.hex(), **labels),
                       'enclosed': enclosed}, 'syntax': {}}
    patterns = {
        'P05_EV01_001': 'Atlas: North', 'P05_EV01_002': r'Blue: West\nRed: East',
        'P05_EV01_003': 'Gold: South', ward.SINGLE: r'／：Start\k',
        ward.THREAD: r'\n'.join(r'\4</: Test>\k' if i % 2 == 0 else
                                r'\5<Guest: More\ntext>\k' for i in range(15)),
    }
    rows = {key: {'messageEN': value, 'messageJP': value, 'chrName': '', 'seList': []}
            for key, value in patterns.items()}
    for key in ward.COUNTS:
        config['syntax'][key] = dict.fromkeys(gh.FIELDS, ward.witness(patterns[key], ward.spans(key, patterns[key])))
    text = json.dumps({'MessageDic': rows}, ensure_ascii=False).encode()
    return prefix + pack('<I', len(text)) + text + bytes(-len(text) % 4) + bytes(4), config


class WardChatTests(TestCase):
    def setUp(self):
        self.raw, self.config = fixture()
        self.codec = ward.WardAngledChat()
        self.en = gh.locale_envelope('en')
        self.original = self.codec.parse(self.en + self.raw, self.config)
        self.parts = [u for u in self.original.units if '.chat.' in u.key]

    def test_exact_undo_and_untouched_other_locale(self):
        self.assertEqual(len(self.parts), 16)
        self.assertEqual([u.speaker for u in self.parts], ['／'] + ['/', 'Guest'] * 7 + ['/'])
        for lang in gh.FIELDS:
            header = gh.locale_envelope(lang)
            raw = header + self.raw
            doc = self.codec.parse(raw, self.config)
            self.assertEqual(self.codec.render(doc, {}, self.config), raw)
            edits = {u.key: 'New ' + u.source for u in self.parts}
            out = self.codec.render(doc, edits, self.config)
            self.assertEqual(ward.restore_chat_fields(self.raw, out[len(header):], header), self.raw)
            fresh = self.codec.parse(out, self.config)
            restored = self.codec.render(fresh, {u.key: u.source for u in self.parts}, self.config)
            self.assertEqual(restored, raw)

    def test_injected_syntax_or_missing_controls(self):
        unit = next(u for u in self.parts if r'\n' in u.source)
        for value in ('', 'new', r'Other\k\n', r'Other>\n', r'＜Hello＞\n', r'new%Q\n', '\x00'):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(self.original, {unit.key: value}, self.config)

    def test_package_rejects_relabelled_source_and_metadata_changes(self):
        entry = SimpleNamespace(prefix=gh.decode_native(self.raw).prefix, envelope=self.en, bom=b'')
        pkg = ward.WardAngledResources()
        pin = ward.sha256(entry.prefix).hexdigest()
        with patch.object(ward, 'TABLE_PIN', pin):
            for bad in (self.raw.replace(b'Guest:', b'Other:'),
                        self.raw.replace(b'Guest:', b'Other:', 1),
                        self.raw.replace(b'Atlas:', b'Other:')):
                with self.assertRaises(GameAssetError):
                    pkg.validate_text_replacement(entry, self.raw, bad)
            edits = {self.parts[1].key: 'Good'}
            out = self.codec.render(self.original, edits, self.config)[len(self.en):]
            pkg.validate_text_replacement(entry, self.raw, out)
            with self.assertRaises(GameAssetError):
                pkg.validate_text_replacement(entry, self.raw, out.replace(b'Guest:', b'Other:'))
