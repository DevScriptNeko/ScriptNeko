"""Owned Tyrano syntax fixtures, no game assets. SPDX-License-Identifier: GPL-3.0-only"""
from dataclasses import replace
import unittest

from plugins.vn_tyrano_electron.scenario import TyranoScenario, VARIANT
from scriptneko.sdk import FormatError, PluginContext
from scriptneko.sdk.testing import exercise

CONFIG = {"variant": VARIANT, "language": "unfiltered"}


class TyranoTests(unittest.TestCase):
    def setUp(self):
        self.adapter = TyranoScenario()

    def parse(self, value):
        return self.adapter.parse(value, CONFIG)

    def test_tag_attribute_comment_label_speaker_and_control_bytes_preserved(self):
        raw = ('\ufeff; own comment\r\n*label|own metadata\r\n#Owned:face\r\n'
               '  Hello[font color="red"]owned text[p] \r\n'
               '@jump storage="owned.ks" target="*next"\r\n').encode()
        document = self.parse(raw)
        self.assertEqual([u.source for u in document.units], ["Hello", "owned text"])
        self.assertEqual([u.speaker for u in document.units], ["Owned", "Owned"])
        output = self.adapter.render(document, {document.units[0].key: "żółw 日本語"}, CONFIG)
        self.assertEqual(output, raw.replace(b"Hello", "żółw 日本語".encode()))
        self.assertEqual(self.adapter.render(document, {}, CONFIG), raw)

    def test_script_html_macro_ignore_blocks_remain_entirely_opaque(self):
        raw = (b'[iscript]\nconst x = "[not a tag]";\n[endscript]\n'
               b'@html\n<script>owned opaque content</script>\n@endhtml\n'
               b'[macro name="owned"]\nNot exposed[iscript]\n[endmacro]\n'
               b'[ignore]\nNot exposed\n[endignore]\nShown[p]\n')
        document = self.parse(raw)
        self.assertEqual([u.source for u in document.units], ["Shown"])
        output = self.adapter.render(document, {document.units[0].key: "Changed"}, CONFIG)
        self.assertEqual(output, raw.replace(b"Shown", b"Changed"))

    def test_nested_tag_brackets_and_quoted_parameters_are_preserved(self):
        raw = b'Before[emb exp="f.owned[0]"]after[p]\n'
        document = self.parse(raw)
        self.assertEqual([u.source for u in document.units], ["Before", "after"])
        output = self.adapter.render(document, {document.units[1].key: "new"}, CONFIG)
        self.assertEqual(output, raw.replace(b"after", b"new"))

    def test_shorter_longer_and_empty_values_have_stable_line_control_keys(self):
        raw = b"First[r]Second[p]\nThird[p]\n"
        document = self.parse(raw)
        for value in ("", "x", ("Long owned text " * 100).rstrip(), "żółw 日本語"):
            with self.subTest(value=value[:10]):
                output = self.adapter.render(document, {document.units[0].key: value}, CONFIG)
                after = self.parse(output)
                self.assertEqual([u.key for u in after.units],
                                 [u.key for u in document.units if u.key != document.units[0].key or value])
                self.assertEqual([u.source for u in after.units if u.key != document.units[0].key], ["Second", "Third"])

    def test_noop_equal_and_reserved_original_literals_are_byte_exact(self):
        raw = b"Text[r]@owned ] original[p]\n"
        document = self.parse(raw)
        self.assertEqual(self.adapter.render(document, {}, CONFIG), raw)
        self.assertEqual(self.adapter.render(document, {u.key: u.source for u in document.units}, CONFIG), raw)

    def test_html_like_plaintext_and_underscore_lines_are_not_exposed(self):
        document = self.parse(b"_  preserve explicit leading space\n<div>opaque</div>\nVisible[p]\n")
        self.assertEqual([u.source for u in document.units], ["Visible"])

    def test_comment_blocks_terminate_only_at_the_exact_boundary(self):
        document = self.parse(b"/*\nNot text[p]\n*/\nOwned[p]\n")
        self.assertEqual([u.source for u in document.units], ["Owned"])
        with self.assertRaises(FormatError):
            self.parse(b"/*\nUnclosed")

    def test_command_injection_markup_and_control_characters_rejected(self):
        document = self.parse(b"Owned[p]\n")
        for value in ("[jump]", "text]", "@jump", "*label", "#speaker", ";comment",
                      "_leading", "/*comment", "*/", "<script>", "a\nb", "a\rb", "\t",
                      " edge", "edge ", "\ufeff", "\u2028", "\ud800", "x\x00y"):
            with self.subTest(value=repr(value)), self.assertRaises(FormatError):
                self.adapter.render(document, {document.units[0].key: value}, CONFIG)

    def test_unknown_keys_types_and_forced_numeric_snapshot_types_rejected(self):
        document = self.parse(b"One[p]\nTwo[p]\n")
        for changed in ({"missing": "x"}, {document.units[0].key: 1}):
            with self.assertRaises(FormatError):
                self.adapter.render(document, changed, CONFIG)
        forged = replace(document, units=(document.units[0], replace(document.units[1], order=True)))
        with self.assertRaises(FormatError):
            self.adapter.render(forged, {}, CONFIG)

    def test_forged_spans_text_units_and_digest_rejected(self):
        document = self.parse(b"Owned[p]\n")
        for forged in (replace(document, units=()),
                       replace(document, state=replace(document.state, digest="0" * 64)),
                       replace(document, state=replace(document.state, text="Other[p]\n")),
                       replace(document, state=replace(document.state, spans=())),
                       replace(document, units=(replace(document.units[0], source="other"),))):
            with self.subTest(forged=forged.state.digest), self.assertRaises(FormatError):
                self.adapter.render(forged, {}, CONFIG)

    def test_binary_bad_encoding_unclosed_tags_and_program_blocks_rejected(self):
        for raw in (b"\xff", b"x\0y", b"x\ry", b"\xef\xbb\xbf\xef\xbb\xbfx",
                    b"Unclosed[tag", b"[iscript]\nnot closed", b"[endscript]\n",
                    b"[iscript]inline body[endscript]\n", b"[not-a-supported-tag\n"):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.parse(raw)
        with self.assertRaises(FormatError):
            self.adapter.parse(b"Owned\n", {"variant": "guess"})

    def test_public_author_harness_roundtrip(self):
        context = PluginContext("vn_tyrano_electron")
        context.register_format(self.adapter)
        raw = b"Owned[r]second[p]\n"
        key = self.parse(raw).units[0].key
        for value in ("", "Short", ("Long " * 100).rstrip(), "żółw 日本語"):
            results = exercise(context, formats=[(self.adapter.format_id, raw, CONFIG, {key: value})])
            self.assertEqual(results[0], raw.replace(b"Owned", value.encode()))

    def test_pinned_english_branch_excludes_other_languages_and_unconditional_text(self):
        raw = (b"Outside opaque\n[if exp=\"sf.fbflang == 0\"]\nEnglish[r]text[p]\n"
               b"[elsif exp=\"sf.fbflang == 2\"]\nChinese placeholder[p]\n"
               b"[else]\nJapanese placeholder[p]\n[endif]\n")
        config = {"variant": VARIANT, "language": "fbflang-0-explicit"}
        document = self.adapter.parse(raw, config)
        self.assertEqual([unit.source for unit in document.units], ["English", "text"])
        output = self.adapter.render(document, {document.units[0].key: "Owned change"}, config)
        self.assertEqual(output, raw.replace(b"English", b"Owned change"))

    def test_nested_story_branches_remain_in_explicit_language_scope(self):
        raw = (b'[if exp="sf.fbflang == 0"]\n[if exp="f.owned"]\nOne\n[else]\nTwo\n[endif]\n'
               b'[else]\nOther language\n[endif]\n')
        config = {"variant": VARIANT, "language": "fbflang-0-explicit"}
        self.assertEqual([unit.source for unit in self.adapter.parse(raw, config).units], ["One", "Two"])

    def test_language_complement_is_not_assumed_english(self):
        config = {"variant": VARIANT, "language": "fbflang-0-explicit"}
        raw = b'[if exp="sf.fbflang == 1"]\nForeign\n[else]\nUnproven complement\n[endif]\n'
        self.assertEqual(self.adapter.parse(raw, config).units, ())

    def test_unqualified_language_property_spellings_make_both_arms_opaque(self):
        config = {"variant": VARIANT, "language": "fbflang-0-explicit"}
        for expression in ('sf . fbflang == 1', "sf['fbflang'] == 1", 'sf["fbflang"] == 1',
                           'sf["fbf"+"lang"] == 1', 'sf["\\u0066bflang"] == 1'):
            raw = ('[if exp="sf.fbflang == 0"]\nOuter English\n[if exp=\'' + expression
                   + '\']\nUnqualified foreign\n[else]\nUnqualified complement\n[endif]\n[endif]\n').encode()
            with self.subTest(expression=expression):
                self.assertEqual([unit.source for unit in self.adapter.parse(raw, config).units], ["Outer English"])

    def test_duplicate_else_and_elsif_after_else_refused(self):
        for tail in (b"[else]", b'[elsif exp="f.other"]'):
            with self.subTest(tail=tail), self.assertRaises(FormatError):
                self.parse(b'[if exp="f.owned"]\nOne\n[else]\nTwo\n' + tail + b'\nThree\n[endif]\n')

    def test_unqualified_language_expression_is_opaque_and_unicode_macro_tokens_preserved(self):
        raw = ('[if exp="sf.fbflang > 0"]\nOpaque\n[else]\nAlso opaque\n[endif]\n'
               '[if exp="sf.fbflang == 0"]\n[衣装_設定]Owned[p]\n[endif]\n').encode()
        config = {"variant": VARIANT, "language": "fbflang-0-explicit"}
        self.assertEqual([unit.source for unit in self.adapter.parse(raw, config).units], ["Owned"])

    def test_punctuation_macro_identifiers_are_opaque_control_tokens(self):
        raw = '[if exp="sf.fbflang == 0"]\n[「]Owned[」][p]\n[endif]\n'.encode()
        config = {"variant": VARIANT, "language": "fbflang-0-explicit"}
        document = self.adapter.parse(raw, config)
        self.assertEqual([unit.source for unit in document.units], ["Owned"])
        self.assertEqual(self.adapter.render(document, {document.units[0].key: "Changed"}, config),
                         raw.replace(b"Owned", b"Changed"))


if __name__ == "__main__":
    unittest.main()
