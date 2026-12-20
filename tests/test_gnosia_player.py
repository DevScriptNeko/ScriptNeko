# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic GNOSIA player data. No game installation or game assets required."""
from hashlib import sha256
from io import BytesIO
from struct import pack
import unittest
from unittest.mock import patch

from plugins.vn_gnosia_tables import player
from plugins.vn_unity_container.texture_package import VARIANT
from scriptneko.sdk import GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png


def texture(fmt, width, height, size, mips=1, *, offset=None):
    head = (bytes(12) + pack("<5I", width, height, size, fmt, mips) + bytes(8)
            + pack("<II", 1, 2) + bytes(32))
    if offset is None:
        return head + pack("<I", size)
    path = b"resources.assets.resS"
    return head + pack("<4I", 0, offset, size, len(path)) + path + bytes(-len(path) % 4)


def resources(offset=349552):
    objects = {
        7: texture(12, 512, 512, 349552, 10, offset=0),
        8: bytes(108),
        9: texture(1, 512, 512, 512**2) + bytes(512**2 + 12),
        10: texture(1, 1024, 1024, 1024**2, offset=offset),
    }
    meta = player.UNITY.encode() + b"\0" + pack("<iBIiBh", 19, 0, 1, 28, 0, -1) + bytes(16)
    meta += pack("<I", len(objects))
    body = b""
    for path_id, payload in objects.items():
        body += bytes(-len(body) % 8)
        meta += bytes(-len(meta) % 4) + pack("<qIIi", path_id, len(body), len(payload), 0)
        body += payload
    meta += bytes(13)
    start = len(meta) + 20
    head = pack(">4I", len(meta), start + len(body), 21, start) + bytes(4)
    return {player.RESOURCES: BytesIO(head + meta + body),
            player.RESOURCES + ".resS": BytesIO(bytes(349552 + 1024**2))}


class PlayerCodecTests(unittest.TestCase):
    def setUp(self):
        self.pkg = player.PlayerPackage()
        self.context = NativePackageContext("en", "pl")
        self.config = {"variant": VARIANT, "unity_version": player.UNITY,
                       "asset_file": player.RESOURCES, "resource_files": [player.RESOURCES + ".resS"]}

    def test_mask_is_bottom_up_gray_with_lossless_empty_suffix(self):
        codec = player.PlayerAlpha8()
        config = {"variant": codec.variant, "unity_version": player.UNITY}
        head = texture(1, 2, 2, 4)
        raw = head + bytes((1, 2, 3, 4)) + bytes(12)
        doc = codec.decode(raw, config)
        frame = doc.frames[0]
        _, _, pixels = decode_png_rgba(frame.png)
        self.assertEqual(pixels[::4], bytes((3, 4, 1, 2)))
        self.assertEqual(pixels[3::4], bytes([255]) * 4)
        self.assertEqual(codec.encode(doc, {}, config), raw)
        edit = encode_rgba_png(2, 2, bytes((8, 8, 8)) + pixels[3:])
        out = codec.encode(doc, {frame.frame_id: edit}, config)
        self.assertEqual(out, head + bytes((1, 2, 8, 4)) + bytes(12))
        for bad in (b"\x00\x01\x00\xff", bytes(4)):
            with self.assertRaises(GameAssetError):
                codec.encode(doc, {frame.frame_id: encode_rgba_png(2, 2, bad * 4)}, config)
        with self.assertRaises(GameAssetError):
            codec.decode(raw[:-1] + b"\x01", config)

    def test_native_families_require_their_own_layout(self):
        for codec, fmt, size in ((player.PlayerRaw(), 4, 64), (player.PlayerBc1(), 10, 8),
                                 (player.PlayerBc3(), 12, 16)):
            config = {"variant": codec.variant, "unity_version": player.UNITY}
            raw = texture(fmt, 4, 4, size) + bytes(size)
            doc = codec.decode(raw, config)
            self.assertEqual(codec.encode(doc, {}, config), raw)
            with self.assertRaises(GameAssetError):
                codec.decode(texture(1, 4, 4, 16) + bytes(16), config)
            with self.assertRaises(GameAssetError):
                codec.decode(raw, {**config, "unity_version": "2019.4.18f1"})

    @patch.object(player, "EMPTY_SHA256", sha256(bytes(108)).hexdigest())
    def test_sidecar_is_appended_and_inline_mask_stays_inline(self):
        src = resources()
        idx = self.pkg.inspect(src, self.config, context=self.context)
        self.assertEqual([m.name for m in idx.members], [
            "player/bc3/p7.texture2d", "player/alpha8/p9.texture2d", "player/alpha8/p10.texture2d"])
        updates = {}
        for m in idx.members[1:]:
            stream = BytesIO()
            self.pkg.read_member(src, idx, m.key, stream, self.config, context=self.context)
            stream.seek(len(m.state.prefix))
            stream.write(b"\x01")
            updates[m.key] = stream
        out = {k: BytesIO() for k in src}
        self.pkg.rebuild(src, idx, updates, out, self.config, context=self.context)
        after = self.pkg.inspect(out, self.config, context=self.context)
        self.assertEqual(after.members, idx.members)
        self.assertEqual(after.members[1].state.tail, bytes(12))
        resource = player.RESOURCES + ".resS"
        self.assertEqual(after.members[2].state.layout.stream_offset, len(src[resource].getvalue()))
        self.assertTrue(out[resource].getvalue().startswith(src[resource].getvalue()))
        for key, update in updates.items():
            stream = BytesIO()
            self.pkg.read_member(out, after, key, stream, self.config, context=self.context)
            self.assertEqual(stream.getvalue(), update.getvalue())
        with self.assertRaises(GameAssetError):
            self.pkg.inspect(resources(offset=0), self.config, context=self.context)

    def test_wrong_sidecar_and_unrecognized_empty_record_are_rejected(self):
        with self.assertRaises(GameAssetError):
            self.pkg.validate_config({**self.config, "resource_files": [player.SHARED + ".resS"]})
        with self.assertRaises(GameAssetError):
            self.pkg.inspect(resources(), self.config, context=self.context)

