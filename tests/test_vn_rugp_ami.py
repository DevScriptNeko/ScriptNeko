# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic, independently assembled Amaterasu containers. No game assets."""

from dataclasses import replace
from io import BytesIO
import struct
import unittest
import zlib

from plugins.vn_rugp.ami import AmiArchive
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError


_CODEC = "vn_rugp:ami"
_CONFIG = {"variant": "amaterasu-ami-v1"}
_SCRIPT = b"SCR\0" + bytes(range(12))
_GRAPHIC = b"GRP\0" + b"ab" * 100
_ITEMS = ((0xABC, _SCRIPT, False), (10, _GRAPHIC, True), (7, b"opaque", True))


def _archive(items=_ITEMS):
    start = (len(items) + 1) * 16
    header = struct.pack("<4sIII", b"AMI\0", len(items), start, 0)
    bodies = b""
    for object_id, payload, packed in items:
        body = zlib.compress(payload, 1) if packed else payload
        header += struct.pack("<IIII", object_id, start + len(bodies), len(payload),
                              len(body) if packed else 0)
        bodies += body
    return header + bodies


def _set32(data, offset, number):
    return data[:offset] + struct.pack("<I", number) + data[offset + 4:]


class AmiTests(unittest.TestCase):
    def setUp(self):
        self.registry = GameAssetRegistry()
        self.registry.register_archive_codec(AmiArchive())
        self.source = BytesIO(_archive())
        self.index = self.registry.inspect(_CODEC, self.source, _CONFIG)

    def _rebuild(self, edits):
        output = BytesIO()
        streams = {key: BytesIO(data) for key, data in edits.items()}
        self.registry.rebuild(_CODEC, self.source, self.index, streams, output, _CONFIG)
        self.assertEqual(self.source.getvalue(), _archive())
        return output.getvalue()

    def test_explicit_config_no_op_and_stable_names(self):
        self.assertEqual([(member.key, member.name) for member in self.index.members], [
            ("00000abc", "00000abc.scr"), ("0000000a", "0000000a.grp"), ("00000007", "00000007.dat"),
        ])
        self.assertEqual(self._rebuild({}), _archive())
        self.assertEqual(self._rebuild({"0000000a": _GRAPHIC, "00000abc": _SCRIPT}), _archive())
        for config in ({}, {"variant": "other"}, {**_CONFIG, "extra": True}):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.registry.inspect(_CODEC, self.source, config)

    def test_two_edits_native_directory_and_fresh_reads(self):
        changed = {"00000abc": _SCRIPT + b"bytes", "0000000a": _GRAPHIC[:16]}
        rebuilt = self._rebuild(changed)
        header = struct.unpack_from("<4sIII", rebuilt)
        self.assertEqual(header, (b"AMI\0", 3, 64, 0))
        first, second, third = struct.iter_unpack("<IIII", rebuilt[16:64])
        self.assertEqual(first, (0xABC, 64, len(_SCRIPT) + 5, 0))
        self.assertEqual(second[:3], (10, 64 + first[2], 16))
        self.assertEqual(third[:3], (7, second[1] + second[3], 6))
        self.assertEqual(zlib.decompress(rebuilt[second[1]:third[1]]), _GRAPHIC[:16])
        self.assertEqual(rebuilt[third[1]:], zlib.compress(b"opaque", 1))
        registry = GameAssetRegistry()
        registry.register_archive_codec(AmiArchive())
        source = BytesIO(rebuilt)
        index = registry.inspect(_CODEC, source, _CONFIG)
        self.assertEqual([m.name for m in index.members], [m.name for m in self.index.members])
        expected = {**changed, "00000007": b"opaque"}
        for key, body in expected.items():
            output = BytesIO()
            registry.read_member(_CODEC, source, index, key, output, _CONFIG)
            self.assertEqual(output.getvalue(), body)
        result = {}
        registry.read_members(_CODEC, source, index, tuple(reversed(expected)),
                              lambda member, data: result.update({member.key: data}), _CONFIG)
        self.assertEqual(result, expected)

    def test_dispatch_requires_matching_storage_mode_and_minimum_length(self):
        archive = _archive(((1, _GRAPHIC, False), (2, _SCRIPT, True), (3, _SCRIPT[:12], False)))
        index = self.registry.inspect(_CODEC, BytesIO(archive), _CONFIG)
        self.assertEqual([m.name for m in index.members], ["00000001.dat", "00000002.dat", "00000003.dat"])

    def test_malformed_header_ranges_sizes_and_zlib(self):
        data = _archive()
        bad = [b"", data[:12], b"XXX\0" + data[4:], data[:-1], data + b"x"]
        for offset, value in ((4, 0), (4, 100001), (8, 63), (12, 1), (16, 0), (20, 65),
                              (24, 0), (24, 2**31), (32, 0xABC), (36, 64), (40, 4), (40, 400),
                              (44, 2**31), (56, 1), (60, 2**31)):
            bad.append(_set32(data, offset, value))
        compressed = _archive(((1, _GRAPHIC, True),))
        size = len(compressed) - 32
        bad.extend((_set32(compressed + b"x", 28, size + 1), _set32(compressed[:-1], 28, size - 1),
                    compressed[:32] + b"!" + compressed[33:]))
        for i, malformed in enumerate(bad):
            with self.subTest(i=i), self.assertRaises(GameAssetError):
                self.registry.inspect(_CODEC, BytesIO(malformed), _CONFIG)

    def test_stale_index_invalid_replacements_and_aliases(self):
        codec = AmiArchive()
        for edits in ({"00000001": b"x"}, {"00000abc": b"bad"}, {"0000000a": b""}):
            with self.subTest(edits=edits), self.assertRaises(GameAssetError):
                self._rebuild(edits)
        for out in (self.source, BytesIO(b"nonempty")):
            with self.assertRaises(GameAssetError):
                codec.rebuild(self.source, self.index, {}, out, _CONFIG)
        changed = _archive(((0xABC, _SCRIPT[:-1] + b"!", False), *_ITEMS[1:]))
        with self.assertRaises(GameAssetError):
            codec.rebuild(BytesIO(changed), self.index, {}, BytesIO(), _CONFIG)
        with self.assertRaises(GameAssetError):
            codec.read_member(self.source, replace(self.index, state=None), "00000abc", BytesIO(), _CONFIG)
        self.assertEqual(self.source.getvalue(), _archive())

    def test_registry_chunk_limits(self):
        data = _archive(((1, b"x" * (8 * 1024**2 + 1), False),))
        index = self.registry.inspect(_CODEC, BytesIO(data), _CONFIG)
        out = BytesIO()
        self.registry.rebuild(_CODEC, BytesIO(data), index, {}, out, _CONFIG)
        self.assertEqual(out.getvalue(), data)
