# SPDX-License-Identifier: GPL-3.0-only
"""Inert synthetic fixtures. No installation or game assets are needed."""

import json
from hashlib import sha256
from pathlib import Path
from struct import pack
from unittest import TestCase
from unittest.mock import patch
from plugins.vn_nexas_baldr_rows import plugin as extra
from plugins.vn_nexas import controlled as base
from scriptneko.sdk import FormatError
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import read_profile_catalog


def fixture(strings, ops):
    head = (
        pack("<I", len(ops))
        + b"".join(pack("<II", *item) for item in ops)
        + pack("<I", len(strings))
    )
    return head + b"".join(s.encode("cp932") + b"\0" for s in strings) + bytes(
        8
    ), sha256(head).hexdigest()


class BaldrExtended(TestCase):
    def test_controlled_table(self):
        codec = extra.Table()
        config = {"table": "mascotmessage.dat"}
        raw = pack("<II", 1, 1) + b"@VActor_Mascot_03@r@@Alpha@nBravo |\0"
        doc = codec.parse(raw, config)
        (u,) = doc.units
        self.assertIsNone(u.speaker)
        self.assertEqual(len(base.TOKEN.findall(u.source)), 3)
        translated = u.source.replace("Bravo", "Gamma")
        out = codec.render(doc, {u.key: translated}, config)
        self.assertEqual(out, raw.replace(b"Bravo", b"Gamma"))
        self.assertEqual(codec.parse(out, config).units[0].source, translated)
        for bad in (
            translated.replace("_03", "_08"),
            translated + "@n",
            translated + "|",
            translated.replace("Alpha", "@VNew"),
        ):
            with self.assertRaises(FormatError):
                codec.render(doc, {u.key: bad}, config)

    def test_added_literal_is_bound_to_instruction_table(self):
        ops = [(44, 0), (0, 0), (5, 1), (0, 1), (8, 0), (5, 0), (7, 2 << 16 | 13)]
        raw, key = fixture(["Alpha@nBeta"], ops)
        codec = extra.Script()
        cfg = {"variant": base.VARIANT}
        with patch.dict(extra.ROUTES, {key: ({0: 13}, {})}, clear=True):
            doc = codec.parse(raw, cfg)
            (u,) = doc.units
            self.assertIsNone(u.speaker)
            self.assertEqual(codec.render(doc, {}, cfg), raw)
            out = codec.render(doc, {u.key: u.source.replace("Alpha", "Test")}, cfg)
            self.assertEqual(out, raw.replace(b"Alpha", b"Test"))
            with self.assertRaises(FormatError):
                codec.render(doc, {u.key: "Test"}, cfg)
            with self.assertRaises(FormatError):
                codec.parse(fixture(["Alpha"], ops[:-1])[0], cfg)

    def test_bounded_prefix_and_actor(self):
        ops = [
            (0, 0),
            (5, 0),
            (0, 0),
            (5, 0),
            (0, 0),
            (5, 1),
            (0, 1),
            (5, 1),
            (7, 4 << 16 | 345),
        ]
        raw, key = fixture(["Example", "@v12345678@s0003@mo4....."], ops)
        codec = extra.Script()
        cfg = {"variant": base.VARIANT}
        with patch.dict(extra.ROUTES, {key: ({}, {1: 0})}, clear=True):
            doc = codec.parse(raw, cfg)
            (u,) = doc.units
            self.assertEqual(u.speaker, "Example")
            self.assertEqual(len(base.TOKEN.findall(u.source)), 3)
            out = codec.render(doc, {u.key: u.source.replace(".....", "Hello")}, cfg)
            self.assertEqual(out, raw.replace(b".....", b"Hello"))
            self.assertEqual(codec.parse(out, cfg).units[0].speaker, "Example")
            with self.assertRaises(FormatError):
                codec.render(doc, {u.key: u.source.replace("@mo4", "@m04")}, cfg)

    def test_manual_catalog(self):
        root = (
            Path(__file__).resolve().parents[1]
            / "plugins/games/steam-741140-baldr-sky/main"
        )
        meta = json.loads((root / "plugin.json").read_bytes())
        items = read_profile_bundle(root, meta)
        (profile,) = [item for item in items if item.version == "1.14.0"]
        self.assertEqual(len(profile.sources), 11)
        self.assertIn(
            profile.profile_id, read_profile_catalog({"path": root, "manifest": meta})
        )
        previous = next(item for item in items if item.version == "1.8.0")
        for spec in profile.sources:
            old = next(x for x in previous.sources if x.name == spec.name)
            self.assertEqual(old.sha256, spec.sha256)
            if spec.name in {"Config.pac", "Script.pac"}:
                continue
            self.assertEqual(spec.rules[: len(old.rules)], old.rules)
            self.assertEqual(
                len(spec.rules) - len(old.rules), 25 if spec.name == "System.pac" else 0
            )
