"""Synthetic SDK format contracts; does not read game files."""
from dataclasses import replace
import unittest

from scriptneko.sdk import FormatError
from tests.iffound_fixtures import loca_fixture as fixture, string
from plugins.vn_unity_container.iffound_loca_format import IfFoundLoca, VARIANT
from plugins.vn_unity_container.iffound_loca_policy import parse
import struct


class FormatTests(unittest.TestCase):
    def test_visible_units_noop_and_edit(self):
        codec, cfg = IfFoundLoca(), {"variant": VARIANT}
        raw = fixture()
        doc = codec.parse(raw, cfg)
        self.assertEqual([u.key for u in doc.units], ["line-00000", "line-00003"])
        self.assertEqual(codec.render(doc, {}, cfg), raw)
        changed = parse(codec.render(doc, {"line-00000": "Własny tekst"}, cfg))
        self.assertEqual([r.text for r in changed.rows], ["Własny tekst", "[wait] unseen", "", "Another line"])

    def test_protected_unknown_locale_and_tampering(self):
        codec, cfg = IfFoundLoca(), {"variant": VARIANT}
        doc = codec.parse(fixture(), cfg)
        for edits in ({"line-00001": "hidden"}, {"line-00000": "bad [control]"}, {"wrong": "x"}):
            with self.assertRaises(FormatError): codec.render(doc, edits, cfg)
        with self.assertRaises(FormatError): codec.parse(fixture("pl"), cfg)
        with self.assertRaises(FormatError): codec.render(replace(doc, units=()), {}, cfg)
        with self.assertRaises(FormatError): codec.render(doc, {}, {"variant": "unsupported"})

    def test_mutating_mapping_during_capture_is_detected(self):
        codec, cfg = IfFoundLoca(), {"variant": VARIANT}
        doc = codec.parse(fixture(), cfg)
        class Mutating(dict):
            def __getitem__(self, key):
                object.__setattr__(doc, "units", ())
                return super().__getitem__(key)
        with self.assertRaises(FormatError):
            codec.render(doc, Mutating({"line-00000": "Changed"}), cfg)

    def test_edge_whitespace_is_preserved_and_controls_stay_hidden(self):
        values = ["  Owned text\n", "\tAnother line  ", " [wait] hidden ", "  "]
        raw = bytes(range(28)) + string("en") + struct.pack("<i", len(values)) + b"".join(map(string, values))
        codec, cfg = IfFoundLoca(), {"variant": VARIANT}
        doc = codec.parse(raw, cfg)
        self.assertEqual([(u.key, u.source) for u in doc.units], [("line-00000", "Owned text"), ("line-00001", "Another line")])
        output = codec.render(doc, {"line-00000": "Changed", "line-00001": "Edited"}, cfg)
        self.assertEqual([row.text for row in parse(output).rows], ["  Changed\n", "\tEdited  ", " [wait] hidden ", "  "])
        with self.assertRaises(FormatError): codec.render(doc, {"line-00000": " Missing"}, cfg)
        with self.assertRaises(FormatError): codec.render(doc, {"line-00002": "unhide"}, cfg)

    def test_multiline_units_keep_all_line_boundaries(self):
        values = ["  First\r\n\tSecond \n\rThird  ", "Plain\n[wait] hidden", "One\nTwo"]
        raw = bytes(range(28)) + string("en") + struct.pack("<i", len(values)) + b"".join(map(string, values))
        codec, cfg = IfFoundLoca(), {"variant": VARIANT}
        doc = codec.parse(raw, cfg)
        self.assertEqual([u.key for u in doc.units], ["line-00000-part-0000", "line-00000-part-0001", "line-00000-part-0003", "line-00002-part-0000", "line-00002-part-0001"])
        output = codec.render(doc, {"line-00000-part-0000": "One", "line-00000-part-0001": "Two", "line-00000-part-0003": "Three"}, cfg)
        self.assertEqual(parse(output).rows[0].text, "  One\r\n\tTwo \n\rThree  ")
        with self.assertRaises(FormatError): codec.render(doc, {"line-00001-part-0000": "unhide"}, cfg)
        with self.assertRaises(FormatError): codec.render(doc, {"line-00000-part-0000": "line\nbreak"}, cfg)


if __name__ == "__main__":
    unittest.main()
