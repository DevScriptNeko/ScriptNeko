# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic three-language tables. No game files or installed game needed."""

from dataclasses import replace
import struct
import unittest
from unittest.mock import patch

from plugins.vn_gnosia_tables import plugin as codec
from scriptneko.sdk import FormatError, PluginContext


def table(english="Ready {0}"):
    """Four editable cells and an empty English cell inside one group."""
    header = struct.pack("<iqIiq", 0, 0, 1, 1, codec.SCRIPTS[274])
    text, number = codec.packed, codec.INT.pack
    rows = (english, "", "Wait", "Green", "Back")
    return b"".join([
        header, text("SyntheticText"), number(1), text("Example"), number(len(rows)),
        *(number(3) + text("例") + text(value) + text("样") for value in rows),
    ])


class GnosiaRoleTests(unittest.TestCase):
    def setUp(self):
        self.raw = table()
        self.sig = codec.carrier_id(self.raw, codec.fields(self.raw))
        self.config = {"variant": codec.ROLE_SCHEMA}
        self.format = codec.RoleEnglish()
        self.links = {
            "group-0:row-0": "Alex",
            "group-0:row-2": "[actionData.targetP]",
            "group-0:row-3": "[Template · Alex]",
        }

    def test_registration_and_previous_links(self):
        ctx = PluginContext("vn_gnosia_tables")
        codec.setup(ctx)
        self.assertIn(self.format.format_id, ctx.formats)
        self.assertEqual(set(codec.ROLE_LINKS), set(codec.LINKS))
        self.assertEqual(len(codec.ROLE_LINKS), 22)
        labels = [v for group in codec.ROLE_LINKS.values() for v in group.values()]
        self.assertEqual(len(labels), 7099)
        self.assertEqual(sum(v.startswith("[Template · ") for v in labels), 3076)
        self.assertEqual(sum(not v.startswith("[") for v in labels), 430)
        for signature, prior in codec.LINKS.items():
            self.assertLessEqual(prior.items(), codec.ROLE_LINKS[signature].items())

    def test_edit_preserves_slots_template_ownership_and_empty_rows(self):
        with patch.object(codec, "ROLE_LINKS", {self.sig: self.links}):
            doc = self.format.parse(self.raw, self.config)
            self.assertEqual([u.speaker for u in doc.units[:3]], list(self.links.values()))
            self.assertFalse(doc.units[-1].speaker)
            self.assertEqual(self.format.render(doc, {}, self.config), self.raw)
            output = self.format.render(doc, {"group-0:row-0": "Cześć {0}!"}, self.config)
            self.assertEqual(output, table("Cześć {0}!"))
            fresh = self.format.parse(output, self.config)
            self.assertEqual([(u.key, u.speaker) for u in fresh.units],
                             [(u.key, u.speaker) for u in doc.units])

    def test_unknown_carriers_stale_keys_and_non_english_changes_fail(self):
        with self.assertRaises(FormatError):
            self.format.parse(self.raw, self.config)
        with patch.object(codec, "ROLE_LINKS", {self.sig: self.links}):
            for raw in (table("Ready {2}"), table("Ready {0}|"),
                        self.raw.replace("例".encode(), "林".encode()), self.raw[:-1]):
                with self.assertRaises(FormatError):
                    self.format.parse(raw, self.config)
            with self.assertRaises(FormatError):
                self.format.parse(self.raw, {"variant": codec.LINKED_SCHEMA})
            self.links["group-0:row-1"] = "No English cell"
            with self.assertRaises(FormatError):
                self.format.parse(self.raw, self.config)

    def test_corrupt_edit_and_reassigned_speaker_fail(self):
        with patch.object(codec, "ROLE_LINKS", {self.sig: self.links}):
            doc = self.format.parse(self.raw, self.config)
            first = doc.units[0]
            for bad in ("", " ", "No argument", "Hello {0}|separator", "% {0}", "Hello {0}\x00"):
                with self.assertRaises(FormatError):
                    self.format.render(doc, {first.key: bad}, self.config)
            changed = replace(doc, units=(replace(first, speaker="Riley"), *doc.units[1:]))
            with self.assertRaises(FormatError):
                self.format.render(changed, {first.key: "Ready {0}!"}, self.config)
