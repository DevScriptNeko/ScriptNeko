"""Synthetic fixtures for the pinned KAG literal role projections."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from plugins.vn_kirikiri import kag_collage as roles
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.formats import FormatRegistry
from scriptneko.sdk import FormatError


_COLLAGE = (
    '*start\r\n;Invisible[m][k]「Test」[r][me]\r\n'
    '[iscript]\r\nHidden[m][k]「Skip」\r\n[endscript]\r\n'
    '晴子[m][k]「Hello」[r][me]\r\n'
    '[m][k]「Unknown speaker」[r][me]\r\n'
    '空[m][k]「First[l]second」[r][me]\r\n'
    'Nobody[m]Unpinned short form[r][me]\r\n'
)
_CICADAS = (
    '[ps s=image n=晴子  ]First[r]Then[pe]\r\n'
    '[ps storage=image name=少年]Next[pe]\r\n'
    '[ps s=image m=true]Other[pe]\r\n'
    '[ps s=image n=月]Skip[pe][ps]Another[pe]\r\n'
    '[ps s=image n=空]Control\r\n'
    'No carry[r]\r\n'
)
_SOREMATA = (
    '[cm]\\\r\n[image storage=sky]\\\r\n'
    '[cm]晴子\r\n「Morning!」[p]\r\n'
    '[cm]明日\r\n[wait time=15]\\\r\n「No carry」[p]\r\n'
    'Narration[r]\r\n'
)


def _encode(text, encoding):
    return (BOM_UTF16_LE if encoding == 'utf-16-le' else b'') + text.encode(encoding)


class KagLiteralRoleTests(TestCase):
    def setUp(self):
        self.codec = KagScenario()
        self.formats = FormatRegistry()
        self.formats.register(self.codec)
        rows = []
        for game, text in (('collage', _COLLAGE), ('soremata', _SOREMATA), ('cicadas', _CICADAS)):
            hashes = []
            for enc in ('cp932', 'utf-16-le'):
                raw = _encode(text, enc)
                base = self.codec.parse(raw, {'variant': 'kag-text-v1', 'encoding': enc})
                names, _ = roles._classify(base, game)
                hashes.append(roles._fingerprint(base, names))
            rows.append(('', game, *hashes))
        self.enterContext(patch.object(roles, '_LAYOUTS', tuple(rows)))

    def read(self, text, enc='cp932'):
        return self.formats.parse('vn_kirikiri:kag', _encode(text, enc), roles.config(enc))

    def test_collage_only_immediate_literal_names(self):
        d = self.read(_COLLAGE)
        self.assertEqual([u.speaker for u in d.units], ['晴子', None, '空', None, None, None])
        self.assertEqual([u.order for u in d.units], list(range(6)))
        self.assertEqual([u.source for u in d.units], [
            '「Hello」', '「Unknown speaker」', '「First', 'second」', 'Nobody', 'Unpinned short form',
        ])
        self.assertTrue(roles.candidate(d.raw))

    def test_cicadas_literal_attributes_never_inherit_from_the_portrait(self):
        for enc in ('cp932', 'utf-16-le'):
            with self.subTest(enc=enc):
                doc = self.read(_CICADAS, enc)
                self.assertEqual([u.speaker for u in doc.units], ['晴子', '晴子', '少年'] + [None] * 5)
                self.assertTrue(roles.candidate(doc.raw))
                with self.assertRaises(FormatError):
                    self.read(_CICADAS.replace('晴子', '月'), enc)
                cfg = roles.config(enc)
                changed = roles.render(doc, {u.key: 'New text' for u in doc.units}, cfg)
                fresh = roles.parse(changed, cfg)
                self.assertEqual(fresh.units, tuple(replace(u, source='New text') for u in doc.units))

    def test_soremata_preserves_continuations_and_stops_at_controls(self):
        d = self.read(_SOREMATA)
        self.assertEqual([u.source for u in d.units], ['「Morning!」', '明日', '「No carry」', 'Narration'])
        self.assertEqual([u.speaker for u in d.units], ['晴子', None, None, None])
        out = self.formats.render(d, {d.units[0].key: 'Good day!'}, roles.config())
        self.assertEqual(out, d.raw.replace('「Morning!」'.encode('cp932'), b'Good day!'))
        self.assertTrue(roles.candidate(out))
        self.assertEqual(roles.parse(out, roles.config()).units[0].speaker, '晴子')

    def test_order_and_names_survive_changes_to_all_punctuation(self):
        for text in (_COLLAGE, _SOREMATA):
            for enc in ('cp932', 'utf-16-le'):
                with self.subTest(enc=enc, length=len(text)):
                    opts = roles.config(enc)
                    doc = self.read(text, enc)
                    self.assertTrue(roles.candidate(doc.raw))
                    self.assertEqual(self.codec.render(doc, {u.key: u.source for u in doc.units}, opts), doc.raw)
                    prefix = 'Line ' if enc == 'cp932' else 'Łódź ğ ไทย 🌙 '
                    edits = {u.key: prefix + str(u.order) for u in doc.units}
                    result = self.formats.render(doc, edits, opts)
                    self.assertTrue(roles.candidate(result))
                    fresh = roles.parse(result, opts)
                    self.assertEqual(fresh.units, tuple(replace(u, source=edits[u.key]) for u in doc.units))
                    self.assertEqual(result.startswith(BOM_UTF16_LE), enc == 'utf-16-le')

    def test_rejects_nonmatching_names_layout_or_config(self):
        for bad in (_COLLAGE.replace('晴子', '明子'), _COLLAGE.replace('[m][k]', '[m]'),
                    _SOREMATA.replace('[cm]', '[er]'), _SOREMATA.replace('\r\n', '\n')):
            raw = bad.encode('cp932')
            self.assertFalse(roles.candidate(raw))
            with self.assertRaises(FormatError):
                roles.parse(raw, roles.config())
        for cfg in ({}, {'variant': roles.VARIANT}, {**roles.config(), 'encoding': 'utf-8'},
                    {**roles.config(), 'locale': 'ja'}, {**roles.config(), 'variant': 'wrong'}):
            with self.assertRaises(FormatError):
                roles.validate_config(cfg)
        self.assertFalse(roles.candidate(None))
        with self.assertRaises(FormatError):
            roles.parse(_SOREMATA.encode('utf-16-le'), roles.config('utf-16-le'))
        with self.assertRaises(FormatError):
            roles.parse(_encode(_SOREMATA, 'utf-16-le'), roles.config())

    def test_disallows_edits_to_name_and_technical_positions(self):
        for text in (_COLLAGE, _SOREMATA):
            d = self.read(text)
            base = self.codec.parse(d.raw, {'variant': 'kag-text-v1', 'encoding': 'cp932'})
            hidden = {u.key for u in base.units} - {u.key for u in d.units}
            self.assertGreater(len(hidden), 0)
            for key in hidden:
                with self.assertRaises(FormatError):
                    self.codec.render(d, {key: 'Changed'}, roles.config())

    def test_rejects_bad_translation_and_snapshot_mutation(self):
        d = self.read(_COLLAGE)
        for value in ('', ' ', ' first', '@jump', 'bad\nline', 'Ł', '\\', 'foo\\', None):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(d, {d.units[4].key: value}, roles.config())
        with self.assertRaises(FormatError):
            self.codec.render(replace(d, units=(replace(d.units[0], speaker='X'), *d.units[1:])),
                              {d.units[0].key: 'Title'}, roles.config())

        class Mutating(dict):
            def __getitem__(self, key):
                object.__setattr__(d, 'units', ())
                return super().__getitem__(key)

        with self.assertRaises(FormatError):
            self.codec.render(d, Mutating({d.units[0].key: 'Changed'}), roles.config())
