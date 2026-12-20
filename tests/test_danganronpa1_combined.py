# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic byte fixtures only. No installed archive is required."""

from pathlib import Path
from struct import pack
import json
import unittest

from plugins.vn_agar_dr1 import graphics as art, texts as text, mirror
from scriptneko.sdk import FormatError, GameAssetError, encode_rgba_png, decode_png_rgba
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import read_profile_catalog
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest


def fields(*values):
    start = 8 + len(values) * 4
    offsets = [start]
    records = []
    for value in values:
        data = b"\xff\xfe" + value.encode("utf-16-le") + b"\0\0"
        offsets.append(offsets[-1] + len(data))
        records.append(data)
    return pack(f"<{len(values) + 2}I", len(values), *offsets) + b"".join(records)


def lin(ops, *values):
    body = ops + bytes(-len(ops) % 4)
    where = len(body) + 16
    table = fields(*values)
    table += bytes(-len(table) % 4)
    return pack("<4I", 2, 16, where, where + len(table)) + body + table


class Dr1(unittest.TestCase):
    def test_literal_roles_and_controls(self):
        raw = lin(
            bytes.fromhex("702100700304700200007002000170211c70020002"),
            "<CLT 4>Hello<CLT>\nAgain\n",
            "Second",
            "Unknown",
        )
        parser = text.Lin()
        doc = parser.parse(raw, text.LIN)
        self.assertEqual([u.speaker for u in doc.units], [text.NAMES[0], None, None])
        self.assertEqual(parser.render(doc, {}, text.LIN), raw)
        u = doc.units[0]
        translated = u.source.replace("Hello", "World")
        result = parser.render(doc, {u.key: translated}, text.LIN)
        self.assertEqual(
            result,
            raw.replace("Hello".encode("utf-16-le"), "World".encode("utf-16-le")),
        )
        for invalid in [
            translated + " ",
            translated.replace("4", "9"),
            translated.replace("\n", " "),
            translated.replace("World", "<X>  "),
        ]:
            with self.assertRaises(FormatError):
                parser.render(doc, {u.key: invalid}, text.LIN)

    def test_role_does_not_follow_voice_alone(self):
        for actor, voice, expected in [
            (2, 2, text.NAMES[2]),
            (2, 3, None),
            (None, 2, None),
        ]:
            sprite = (
                bytes([0x70, 0x1E, 0, actor, 1, 1, 1]) if actor is not None else b""
            )
            ops = sprite + bytes([0x70, 8, voice, 1, 0, 1, 0, 0x70, 2, 0, 0])
            self.assertEqual(
                text.Lin().parse(lin(ops, "Line"), text.LIN).units[0].speaker, expected
            )
        with self.assertRaises(FormatError):
            text.Lin().parse(lin(bytes.fromhex("70020001"), "Line"), text.LIN)

    def test_paktext_fixed_extent(self):
        parser = text.PakText()
        raw = fields("Hello", "", "\nOther")
        doc = parser.parse(raw, text.PACK)
        self.assertEqual(len(doc.units), 2)
        self.assertEqual(
            parser.render(doc, {doc.units[1].key: "World"}, text.PACK),
            fields("Hello", "", "\nWorld"),
        )
        with self.assertRaises(FormatError):
            parser.render(doc, {doc.units[0].key: "A"}, text.PACK)

    def test_nested_tga_write(self):
        def pak(buf):
            return pack("<II", 1, 8) + buf

        img = art.tga.HEADER.pack(0, 0, 2, 0, 0, 0, 0, 0, 1, 1, 24, 0) + bytes(
            [1, 2, 3]
        )
        raw = pak(pak(img))
        codec = art.PakImages()
        doc = codec.decode(raw, art.PACK)
        (frame,) = doc.frames
        self.assertEqual(codec.encode(doc, {}, art.PACK), raw)
        self.assertEqual(decode_png_rgba(frame.png)[2], bytes([3, 2, 1, 255]))
        target = encode_rgba_png(1, 1, bytes([7, 9, 10, 255]))
        out = codec.encode(doc, {frame.frame_id: target}, art.PACK)
        self.assertEqual(out, raw[:-3] + bytes([10, 9, 7]))
        self.assertEqual(codec.decode(out, art.PACK).frames[0].png, target)
        with self.assertRaises(GameAssetError):
            codec.encode(doc, {"other": target}, art.PACK)

    def test_separate_roles(self):
        from plugins.vn_agar_dr1 import roles

        for sep in (6, 9, 10, 0x14, 0x1F, 0x25, 0x1B, 0x20, 0x2A, 0x34, 0x3A):
            block = bytes([0x70, sep]) + bytes(text.WIDTHS[sep])
            for actor in ("702102", "701e000201010170080201000100"):
                raw = lin(
                    bytes.fromhex(actor) + block + bytes.fromhex("7002000070020001"),
                    "First",
                    "Next",
                )
                base = text.Lin().parse(raw, text.LIN)
                self.assertEqual([u.speaker for u in base.units], [None, None])
                codec = roles.Lin()
                doc = codec.parse(raw, roles.LIN)
                expected = (
                    text.NAMES[2] if sep in {6, 9, 10, 0x14, 0x1F, 0x25} else None
                )
                self.assertEqual([u.speaker for u in doc.units], [expected, None])
                changed = codec.render(doc, {doc.units[0].key: "Other"}, roles.LIN)
                self.assertEqual(
                    codec.parse(changed, roles.LIN).units[0].speaker, expected
                )
                with self.assertRaises(FormatError):
                    codec.parse(raw, text.LIN)
                with self.assertRaises(FormatError):
                    text.Lin().parse(raw, roles.LIN)

    def test_matching_subsequent_portrait(self):
        from plugins.vn_agar_dr1 import matched, roles

        for actor, voice, sep, expected in [
            (2, 2, b"", True),
            (2, 2, bytes.fromhex("70250001"), True),
            (2, None, b"", True),
            (2, 3, b"", False),
            (3, 2, b"", False),
            (2, 2, bytes.fromhex("701b000000"), False),
            (2, 2, bytes.fromhex("702004001e0402"), False),
        ]:
            ops = bytes.fromhex("702102701e00") + bytes([actor, 1, 1, 1])
            if voice is not None:
                ops += bytes([0x70, 8, voice, 1, 0, 1, 0])
            raw = lin(ops + sep + bytes.fromhex("7002000070020001"), "First", "Next")
            prior = roles.Lin().parse(raw, roles.LIN)
            self.assertEqual([u.speaker for u in prior.units], [None, None])
            codec = matched.Lin()
            doc = codec.parse(raw, matched.LIN)
            self.assertEqual(
                [u.speaker for u in doc.units],
                [text.NAMES[2] if expected else None, None],
            )
            changed = codec.render(doc, {doc.units[0].key: "Other"}, matched.LIN)
            self.assertEqual(
                codec.parse(changed, matched.LIN).units[0].speaker, doc.units[0].speaker
            )

    def test_profile(self):
        root = Path(__file__).resolve().parents[1] / "plugins"
        profile = plugin_path(root, "profile_danganronpa1_combined")
        provider = plugin_path(root, "vn_agar_dr1")
        meta = json.loads((profile / "plugin.json").read_bytes())
        validate_manifest(meta)
        validate_manifest(json.loads((provider / "plugin.json").read_bytes()))
        (current,) = read_profile_bundle(profile, meta)
        self.assertEqual(len(current.sources), 4)
        self.assertEqual(
            current.sources[-1].archive.codec_id, mirror.MirrorWad.codec_id
        )
        self.assertEqual(current.sources[-1].sha256, mirror.HASH)
        self.assertIn(
            current.profile_id,
            read_profile_catalog({"path": profile, "manifest": meta}),
        )
