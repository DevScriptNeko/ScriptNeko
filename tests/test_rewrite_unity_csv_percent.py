# SPDX-License-Identifier: GPL-3.0-only
"""Owned public CSV regression: opaque percent fragments cannot lose suffixes."""
from io import BytesIO
import unittest
from unittest.mock import patch

from scriptneko.sdk import FormatError
from plugins.vn_unity_container import csv_literals as CANDIDATE
CONFIG = {'variant': CANDIDATE.VARIANT, 'headers': ['Key', 'English', 'Other'],
          'key_column': 'Key', 'column': 'English'}


def field(value):
    return '"' + value.replace('"', '""') + '"'


def native(text, *, bom=False):
    return (b'\xef\xbb\xbf' if bom else b'') + (
        'Key,English,Other\r\nowned,' + field(text) + ',"Owned opaque sentinel"\r\n'
    ).encode('utf8')


class PercentBoundary(unittest.TestCase):
    def setUp(self):
        self.codec = CANDIDATE.CSVColumnLiterals()

    def test_unknown_conversion_suffixes_cannot_be_reduced_to_bare_percent(self):
        for token in ('%lld', '%hhd', '%zd', '%p', '%n', '%I64d', '%1$lld', "%+12.3I64d", "% lld", "%'lld", "%1$'08d", "%'p"):
            with self.subTest(token=token):
                document = self.codec.parse(native('Owned value ' + token), CONFIG)
                with self.assertRaises(FormatError) as rejected:
                    self.codec.render(document, {document.units[0].key: 'Owned translated %'}, CONFIG)
                self.assertEqual(rejected.exception.diagnostic.code, 'controls')

    def test_retained_opaque_fragments_allow_real_unicode_translation(self):
        for token in ('%lld', '%p', '%I64d', "%1$*.*lld", "%custom_key", "%'lld", "%1$'08d"):
            with self.subTest(token=token):
                document = self.codec.parse(native('Owned value ' + token), CONFIG)
                translated = 'Owned translated Ś日本語 ' + token
                output = self.codec.render(document, {document.units[0].key: translated}, CONFIG)
                self.assertEqual(self.codec.parse(output, CONFIG).units[0].source, translated)
                self.assertTrue(output.endswith(b',"Owned opaque sentinel"\r\n'))

    def test_empty_and_equal_requests_keep_exact_native_bytes(self):
        for text in ('Owned %lld', 'Owned %p', 'Owned %1$lld', 'Owned 50% sure'):
            for bom in (False, True):
                with self.subTest(text=text, bom=bom):
                    raw = native(text, bom=bom)
                    document = self.codec.parse(raw, CONFIG)
                    self.assertEqual(self.codec.render(document, {}, CONFIG), raw)
                    self.assertEqual(self.codec.render(document, {document.units[0].key: text}, CONFIG), raw)

    def test_new_control_cannot_be_injected_from_bare_percent(self):
        document = self.codec.parse(native('Owned %'), CONFIG)
        for token in ('%p', '%lld', '%I64d'):
            with self.subTest(token=token), self.assertRaises(FormatError):
                self.codec.render(document, {document.units[0].key: 'Owned ' + token}, CONFIG)

    def test_adjacent_opaque_tokens_remain_separate_and_ordered(self):
        document = self.codec.parse(native('Owned %lld%p'), CONFIG)
        key = document.units[0].key
        self.assertEqual(CANDIDATE.TOKENS.findall(document.units[0].source), ['%lld', '%p'])
        with self.assertRaises(FormatError):
            self.codec.render(document, {key: 'Owned %p%lld'}, CONFIG)
        output = self.codec.render(document, {key: 'Owned changed %lld%p'}, CONFIG)
        self.assertEqual(self.codec.parse(output, CONFIG).units[0].source, 'Owned changed %lld%p')

    def test_existing_braces_markup_linefeeds_and_standard_placeholders_survive(self):
        source = 'Owned {0} <b>[label]</b> %02d %%\nNext'
        document = self.codec.parse(native(source), CONFIG)
        translated = 'Changed {0} <b>[label]</b> %02d %%\nMore'
        output = self.codec.render(document, {document.units[0].key: translated}, CONFIG)
        self.assertEqual(self.codec.parse(output, CONFIG).units[0].source, translated)
        with self.assertRaises(FormatError):
            self.codec.render(document, {document.units[0].key: translated.replace('%02d', '%')}, CONFIG)

    def test_maximal_unknown_word_is_opaque_without_interpreting_its_meaning(self):
        document = self.codec.parse(native('Owned %unknown_suffix'), CONFIG)
        self.assertEqual(CANDIDATE.TOKENS.findall(document.units[0].source), ['%unknown_suffix'])
        with self.assertRaises(FormatError):
            self.codec.render(document, {document.units[0].key: 'Changed %unknown'}, CONFIG)

    def test_selection_and_native_schema_are_unchanged(self):
        raw = b'Key,English,Other\r\nfirst,"Owned %lld",one\r\nsecond,,two\r\nthird,"Owned plain",three\r\n'
        before = self.codec.parse(raw, CONFIG)
        self.assertEqual([(unit.key, unit.source) for unit in before.units],
                         [('row-000002', 'Owned %lld'), ('row-000004', 'Owned plain')])
        output = self.codec.render(before, {before.units[1].key: 'Changed plain'}, CONFIG)
        self.assertIn(b'first,"Owned %lld",one\r\nsecond,,two\r\n', output)
        self.assertEqual([unit.key for unit in self.codec.parse(output, CONFIG).units], [u.key for u in before.units])


    def test_grouped_or_unqualified_percent_rows_are_opaque_and_not_ai_candidates(self):
        for fragment in ("%(named)s", "%{named}s", "%<named>s", "%[named]s", "%:z", "%?name", "%0(named)s", "%1$(named)s", "%0<name>s", "%0[name]s"):
            with self.subTest(fragment=fragment):
                raw = native("Owned " + fragment)
                document = self.codec.parse(raw, CONFIG)
                self.assertEqual(document.units, ())
                self.assertEqual([d.code for d in document.diagnostics], ["opaque_percent_template"])
                self.assertEqual(self.codec.render(document, {}, CONFIG), raw)
                with self.assertRaises(FormatError):
                    self.codec.render(document, {"row-000002": "Changed %"}, CONFIG)

    def test_opaque_row_and_other_columns_survive_edits_to_qualified_rows(self):
        raw = b'Key,English,Other\r\none,"Owned plain",a\r\ntwo,"Owned %(named)s",b\r\nthree,"Owned %p",c\r\n'
        document = self.codec.parse(raw, CONFIG)
        self.assertEqual([u.key for u in document.units], ["row-000002", "row-000004"])
        output = self.codec.render(document, {"row-000002": "Changed plain"}, CONFIG)
        self.assertIn(b'two,"Owned %(named)s",b\r\n', output)
        fresh = self.codec.parse(output, CONFIG)
        self.assertEqual([u.key for u in fresh.units], [u.key for u in document.units])
        self.assertEqual([d.code for d in fresh.diagnostics], ["opaque_percent_template"])

    def test_row_unit_and_opaque_diagnostic_counts_have_independent_limits(self):
        selected = b'Key,English,Other\r\none,Owned,a\r\ntwo,Other,b\r\n'
        with patch.object(CANDIDATE, "MAX_UNITS", 1), self.assertRaises(FormatError):
            self.codec.parse(selected, CONFIG)
        with patch.object(CANDIDATE, "MAX_ROWS", 2), self.assertRaises(FormatError):
            self.codec.parse(selected, CONFIG)
        opaque = b'Key,English,Other\r\none,%(a)s,a\r\ntwo,%(b)s,b\r\n'
        with patch.object(CANDIDATE, "MAX_UNITS", 1), self.assertRaises(FormatError):
            self.codec.parse(opaque, CONFIG)

    def test_shared_target_strings_are_bounded_before_output_construction(self):
        raw = b'Key,English,Other\r\none,A,a\r\ntwo,B,b\r\n'
        document = self.codec.parse(raw, CONFIG)
        cap = len(raw) + 16
        target = "X" * (cap // 2 + 1)
        with patch.object(CANDIDATE, "MAX_BYTES", cap), self.assertRaises(FormatError) as rejected:
            self.codec.render(document, {u.key: target for u in document.units}, CONFIG)
        self.assertEqual(rejected.exception.diagnostic.code, "limit")
        self.assertIn("aggregate target", rejected.exception.diagnostic.message)


class CSVContractVersion(unittest.TestCase):
    def test_exact_host_contract_rejects_old_profile_and_old_provider(self):
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.game_assets.workspace import profile_capabilities
        from scriptneko.sdk import SingleFileArchiveCodec, CodecRef, GameAssetRule, GameSource, GameProfile
        assets = GameAssetRegistry()
        assets.register_archive_codec(SingleFileArchiveCodec('owned:loose', version='1.0.0'))
        def profile(version):
            return GameProfile('owned:csv-contract', '1.0.0', 'Owned', 'Owned', 'Generated',
                (GameSource('owned.csv', CodecRef('owned:loose', '1.0.0', {'member_name':'owned.csv'}),
                    (GameAssetRule('owned.csv', 'dialogue', CodecRef(CANDIDATE.CSVColumnLiterals.format_id, version, CONFIG)),)),))
        current = FormatRegistry(); current.register(CANDIDATE.CSVColumnLiterals())
        self.assertEqual(CANDIDATE.CSVColumnLiterals.version, '1.1.0')
        self.assertEqual(profile_capabilities(profile('1.1.0'), assets, current), {'read':True, 'write':True, 'reason':None})
        self.assertEqual(profile_capabilities(profile('1.0.0'), assets, current), {'read':False, 'write':False, 'reason':'version'})
        class DeclaredOldContract(CANDIDATE.CSVColumnLiterals): version = '1.0.0'
        old = FormatRegistry(); old.register(DeclaredOldContract())
        self.assertEqual(profile_capabilities(profile('1.1.0'), assets, old), {'read':False, 'write':False, 'reason':'version'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
