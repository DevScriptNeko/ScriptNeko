# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
from types import SimpleNamespace
import json
import unittest

from plugin_manifest import validate_manifest
from plugins.resource_akai_as import plugin as as_format
from scriptneko.sdk import FormatError

CFG = as_format.REVIEWED


def scenario(*headers):
    return (
        "\ufeff// example\r\n"
        + "".join(
            f"{header}{{\r\n\tLine {i}\r\n}}\r\n" for i, header in enumerate(headers)
        )
    ).encode("utf-8")


class ReviewedAS(unittest.TestCase):
    def setUp(self):
        self.codec = as_format.ReviewedMessages()

    def test_registration_preserves_existing_provider(self):
        folder = Path(as_format.__file__).parent
        manifest = json.loads((folder / "plugin.json").read_bytes())
        validate_manifest(manifest)
        formats, archives = [], []
        as_format.setup(
            SimpleNamespace(
                register_format=formats.append, register_archive_codec=archives.append
            )
        )
        self.assertEqual([x.format_id for x in formats], manifest["formats"])
        self.assertEqual([x.codec_id for x in archives], manifest["archive_codecs"])
        with self.assertRaises(FormatError):
            formats[0].validate_config(CFG)
        with self.assertRaises(FormatError):
            self.codec.validate_config(as_format.CONFIG)

    def test_known_headers_byte_preserved_and_existing_keys_stable(self):
        raw = scenario(
            "WIN_MES_V((OnikiriLeader, -1, PAN_C, V03_0857)",
            "WIN_ES_V(Momoko, 2, PAN_C, V07_0447)",
            "WIN_MES()",
            "WIN_ME1S_V(Kaya, -1, PAN_C, V04_0393)",
            "WIN_MES_VKohaku'sUncle, -1, PAN_C, V22_0008A)",
            "WIN_MES_N(Narrator)",
        )
        old = as_format.Messages().parse(raw, as_format.CONFIG)
        doc = self.codec.parse(raw, CFG)
        self.assertEqual(
            [u.speaker for u in doc.units],
            ["OnikiriLeader", "Momoko", None, "Kaya", "Kohaku'sUncle", "Narrator"],
        )
        self.assertEqual([u.key for u in old.units], [doc.units[i].key for i in (2, 5)])
        self.assertEqual(self.codec.render(doc, {}, CFG), raw)
        edited = self.codec.render(
            doc, {u.key: f"Próba {i}" for i, u in enumerate(doc.units)}, CFG
        )
        self.assertEqual(edited, raw.replace(b"Line", "Próba".encode()))
        reread = self.codec.parse(edited, CFG)
        self.assertEqual(
            self.codec.render(reread, {u.key: u.source for u in doc.units}, CFG), raw
        )

    def test_only_exact_irregular_fields(self):
        raw = scenario(
            "WIN_MES_V(One-eyedOnmyouji 0, PAN_C, V05_0014)",
            "WIN_MES_V(One-eyedOnmyouji 1, PAN_C, V05_0015)",
            "WIN_MES_V(One-eyedOnmyouji 0, PAN_C, null)",
            "WIN_MES_V(One-eyedOnmyouji 1, PAN_C, V05_0014)",
            "WIN_MES_V(One-eyedOnmyouji 0, PAN_C, V05_0023)",
            "WIN_MES_V(Unknown 0, PAN_C, null)",
            "WIN_MES_V(――, 1, PAN_C, V05_0015)",
            "WIN_MES_TNLV(PAN_C, V05_0015)",
            "WIN_ES_V(Momoko, 2, PAN_C, V07_0448)",
            "WIN_MES_V((OnikiriLeader, 0, PAN_C, V03_0857)",
            "//WIN_ME1S_V(Kaya, -1, PAN_C, V04_0393)",
            "WIN_MES_VKohaku'sUncle, -1, PAN_C, V22_0008B)",
        )
        doc = self.codec.parse(raw, CFG)
        self.assertEqual(
            [u.speaker for u in doc.units], ["One-eyedOnmyouji"] * 3 + [None] * 5
        )
        self.assertEqual(self.codec.render(doc, {}, CFG), raw)

    def test_prose_and_controls(self):
        raw = "WIN_MES(){\r\n<Letter>\r\n#c31word#c00↓\r\n}\r\n".encode()
        doc = self.codec.parse(raw, CFG)
        (unit,) = doc.units
        value = "<List>\n#c31słowo#c00↓"
        self.assertEqual(
            self.codec.render(doc, {unit.key: value}, CFG),
            raw.replace(b"Letter", b"List").replace(b"word", "słowo".encode()),
        )
        for candidate in (
            "List",
            ">List<",
            "<//>",
            "<#c10>",
            "<}x>",
            "<x\ny>",
            "<a\0b>",
        ):
            with self.subTest(candidate=candidate), self.assertRaises(FormatError):
                self.codec.render(
                    doc, {unit.key: value.replace("<List>", candidate)}, CFG
                )
        for marker in ("#c31", "#c00", "↓"):
            with self.subTest(marker=marker), self.assertRaises(FormatError):
                self.codec.render(doc, {unit.key: value.replace(marker, "")}, CFG)
