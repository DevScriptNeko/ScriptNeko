"""Synthetic fixtures only. No game data or installations are required."""
from dataclasses import replace
from codecs import BOM_UTF16_LE
from unittest import TestCase
from unittest.mock import patch

from plugins.vn_kirikiri import kag_labels as labels
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.formats import FormatRegistry
from scriptneko.sdk import FormatError


_SETTINGS = {'variant': 'kag-bracket-label-v1', 'encoding': 'cp932'}
_BASE = {'variant': 'kag-text-v1', 'encoding': 'cp932'}
_FIXTURE = (
    '*start\r\n;【Comment】[r]\r\n'
    '[iscript]\r\n【Hidden】[r]\r\n[endscript]\r\n'
    '[macro name=sample]\r\n【Unseen】[r]\r\n[endmacro]\r\n'
    '【春】[r]\r\n「Good morning」[p]\r\n'
    'Narration[r]\r\n'
    '【？？】[r]\r\n「Who is it?」[p]\r\n'
    '【A・B】[r]\r\n「Hello」[p]\r\n'
    '【春】[r]\r\n[wait time=10]\r\n「Waiting」[p]\r\n'
    '【A】[r]\r\n「First[l]second」[p]\r\n'
).encode('cp932')


class KagLabelsTests(TestCase):
    def setUp(self):
        self.codec = KagScenario()
        self.formats = FormatRegistry()
        self.formats.register(self.codec)
        base = self.codec.parse(_FIXTURE, _BASE)
        layout, _ = labels._structure(base)
        self.enterContext(patch.object(labels, '_LAYOUT_SHA256', layout))
        self.unicode_raw = BOM_UTF16_LE + _FIXTURE.decode('cp932').encode('utf-16-le')
        wide = self.codec.parse(self.unicode_raw, {**_BASE, 'encoding': 'utf-16-le'})
        wide_layout, _ = labels._structure(wide)
        self.enterContext(patch.object(labels, '_UTF16_LAYOUT_SHA256', wide_layout))

    def parse(self, raw=_FIXTURE):
        return self.formats.parse('vn_kirikiri:kag', raw, _SETTINGS)

    def test_strict_attribution_and_separate_labels(self):
        doc = self.parse()
        self.assertTrue(labels.candidate(_FIXTURE))
        self.assertEqual([u.order for u in doc.units], list(range(7)))
        self.assertEqual([u.speaker for u in doc.units], ['春', None, None, None, None, 'A', None])
        self.assertEqual([u.source for u in doc.units], [
            '「Good morning」', 'Narration', '「Who is it?」', '「Hello」', '「Waiting」',
            '「First', 'second」',
        ])
        self.assertEqual(self.codec.render(doc, {u.key: u.source for u in doc.units}, _SETTINGS), _FIXTURE)

    def test_unquoted_source_exception_is_stable(self):
        base = self.codec.parse(_FIXTURE, _BASE)
        with patch.object(labels, '_UNQUOTED', base.units[0].key):
            doc = self.parse()
            self.assertIsNone(doc.units[0].speaker)
            self.assertEqual(doc.units[5].speaker, 'A')

    def test_translation_keeps_names_and_escapes_control_literals(self):
        doc = self.parse()
        edits = {doc.units[0].key: 'Good night', doc.units[5].key: 'One[wait]'}
        changed = self.formats.render(doc, edits, _SETTINGS)
        self.assertEqual(changed, _FIXTURE.replace('「Good morning」'.encode('cp932'), b'Good night')
                         .replace('「First'.encode('cp932'), b'One[[wait]'))
        self.assertTrue(labels.candidate(changed))
        self.assertEqual(self.parse(changed).units, tuple(
            replace(u, source=edits.get(u.key, u.source)) for u in doc.units))

    def test_unknown_editions_and_label_tampering(self):
        self.assertFalse(labels.candidate(None))
        self.assertFalse(labels.candidate(b'Other text'))
        for data in (_FIXTURE.replace('春'.encode('cp932'), b'B', 1),
                     _FIXTURE.replace(b'[wait time=10]', b'[wait time=100]'),
                     _FIXTURE.replace(b'[r]\r\n', b'[r]\n'),
                     _FIXTURE.replace(b'[p]', b'[jump]'), b'\x81'):
            with self.subTest(length=len(data)):
                self.assertFalse(labels.candidate(data))
                with self.assertRaises(FormatError):
                    self.parse(data)

    def test_configuration_is_exact(self):
        for config in ({}, {'variant': labels.VARIANT}, {**_SETTINGS, 'encoding': 'utf-8'},
                       {**_SETTINGS, 'locale': 'ja'}, {**_SETTINGS, 'speakers': ['A']}):
            with self.subTest(config=config), self.assertRaises(FormatError):
                labels.parse(_FIXTURE, config)

    def test_explicit_utf16_roundtrip_and_non_japanese_targets(self):
        opts = labels.config('utf-16-le')
        self.assertEqual(labels.config(), _SETTINGS)
        self.assertTrue(labels.candidate(self.unicode_raw))
        wide = self.formats.parse('vn_kirikiri:kag', self.unicode_raw, opts)
        self.assertEqual(wide.units, self.parse().units)
        same = {u.key: u.source for u in wide.units}
        self.assertEqual(self.codec.render(wide, same, opts), self.unicode_raw)
        text = 'Łódź, İstanbul, Hà Nội, ไทย, عربي, 🌙'
        edited = self.formats.render(wide, {wide.units[0].key: text}, opts)
        self.assertEqual(edited, self.unicode_raw.replace('「Good morning」'.encode('utf-16-le'),
                                                         text.encode('utf-16-le')))
        self.assertTrue(labels.candidate(edited))
        fresh = self.formats.parse('vn_kirikiri:kag', edited, opts)
        self.assertEqual(fresh.units, (replace(wide.units[0], source=text), *wide.units[1:]))
        with self.assertRaises(FormatError):
            self.codec.render(wide, same, _SETTINGS)

    def test_utf16_requires_le_bom_and_strict_bytes(self):
        opts = labels.config('utf-16-le')
        for bad in (self.unicode_raw[2:], self.unicode_raw[:-1],
                    b'\xfe\xff' + self.unicode_raw[2:], _FIXTURE):
            with self.assertRaises(FormatError):
                labels.parse(bad, opts)
        with self.assertRaises(FormatError):
            labels.parse(self.unicode_raw, _SETTINGS)
        self.assertFalse(labels.candidate(self.unicode_raw[2:]))
        with self.assertRaises(FormatError):
            labels.config('utf-16')

    def test_label_keys_and_invalid_values_are_rejected(self):
        doc = self.parse()
        label = self.codec.parse(_FIXTURE, _BASE).units[0]
        self.assertNotIn(label.key, {u.key for u in doc.units})
        with self.assertRaises(FormatError):
            self.codec.render(doc, {label.key: 'Renamed'}, _SETTINGS)
        for value in ('', ' ', ' first', '@jump', 'foo\nbar', 'Ł', None):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: value}, _SETTINGS)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {doc.units[1].key: '【New】'}, _SETTINGS)

    def test_rejects_counterfeit_metadata_and_snapshot(self):
        doc = self.parse()
        for bad in (replace(doc, units=(replace(doc.units[0], speaker='B'), *doc.units[1:])),
                    replace(doc, state=replace(doc.state, layout='bad')),
                    replace(doc, api_version=True)):
            with self.assertRaises(FormatError):
                self.codec.render(bad, {doc.units[0].key: 'Morning'}, _SETTINGS)

    def test_translation_mapping_cannot_mutate_snapshot(self):
        doc = self.parse()

        class Mutating(dict):
            def __getitem__(self, key):
                object.__setattr__(doc, 'units', ())
                return super().__getitem__(key)

        with self.assertRaises(FormatError):
            self.codec.render(doc, Mutating({doc.units[0].key: 'Morning'}), _SETTINGS)

    def test_regular_kag_still_exposes_all_original_spans(self):
        doc = self.codec.parse(_FIXTURE, _BASE)
        self.assertEqual(len(doc.units), 12)
        self.assertEqual(doc.units[0].source, '【春】')
        self.assertFalse(any(u.speaker for u in doc.units))
