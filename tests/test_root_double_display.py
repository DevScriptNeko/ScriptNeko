# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic channel and alias fixtures, no game data required."""

from pathlib import Path
from struct import pack_into
from unittest import TestCase
from unittest.mock import patch
import json

from plugins.vn_yeti_regista_voice86 import display as c
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_patches import root_double_inline_stock as writer
from scriptneko.sdk import FormatError
from tests.profile_paths import plugin_path


def fixture():
    scene = bytearray(512)
    pack_into("<I", scene, 0, 4)
    for position, text in (
        (128, b"Local name"),
        (152, b"{Body}%N"),
        (180, b"Other"),
        (205, b"Extra"),
    ):
        scene[position : position + len(text)] = text
    pack_into("<BHI", scene, 4, 0x85, 70, 152)
    pack_into("<BHHI", scene, 11, 0x86, 1, 0xFFFF, 128)
    pack_into("<BHHI", scene, 20, 0x86, 2, 42, 152)
    pack_into("<BHI", scene, 29, 0x85, 71, 205)
    pack_into("<BHHI", scene, 36, 0x45, 0xFFFF, 1, 180)
    ending = next(iter(c.sn.ENDINGS))
    scene[45 : 45 + len(ending)] = ending
    raw = bytes(scene)
    key = "aux-854700-0000001d"
    alias = "86-00000014"
    plan = (
        512,
        c.sn.digest(raw[-256:]),
        c.fingerprint(raw, 512, [7, 25, 32, 41]),
        {key: 32},
        {alias: 7},
        {key: 128},
        {},
    )
    return raw, key, alias, plan


class DisplayChannels(TestCase):
    def setUp(self):
        self.raw, self.extra, self.alias, self.plan = fixture()
        context = patch.dict(c.LAYOUTS, {512: [self.plan]})
        context.start()
        self.addCleanup(context.stop)
        self.codec = c.DisplayScene()
        self.doc = self.codec.parse(self.raw, c.CONFIG)

    def test_native_shared_addresses_and_local_labels(self):
        assert self.codec.render(self.doc, {}, c.CONFIG) == self.raw
        edits = {self.extra: "Visible", self.alias: "{Revised}%N"}
        body = self.codec.render(self.doc, edits, c.CONFIG)
        assert c.ptr(body, 7) == c.ptr(body, 25) != 152
        assert c.ptr(body, 32) != 205
        units = {u.key: u for u in self.codec.parse(body, c.CONFIG).units}
        for key, text in edits.items():
            assert units[key].speaker == "Local name" and units[key].source == text

    def test_torn_shared_pointer_and_changed_control_rejected(self):
        data = bytearray(self.raw)
        pack_into("<I", data, 7, 180)
        with self.assertRaises(FormatError):
            self.codec.parse(bytes(data), c.CONFIG)
        data = bytearray(self.raw)
        data[30] = 70
        with self.assertRaises(FormatError):
            self.codec.parse(bytes(data), c.CONFIG)
        for value in ("", " ", "bad\x00", "abc%N", "{}", "\u2603", "x" * 2001):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(self.doc, {self.extra: value}, c.CONFIG)

    def test_additive_six_source_profile(self):
        root = Path(__file__).resolve().parents[1] / "plugins"
        profile = plugin_path(root, "profile_root_double_native")
        meta = json.loads((profile / "plugin.json").read_bytes())
        revisions = read_profile_bundle(profile, meta)
        old, new, paired = revisions[-3:]
        from plugins.vn_yeti_regista_voice86 import paired as pc
        assert (paired.profile_id, paired.version) == pc.PROFILE
        assert paired.sources[1:] == new.sources[1:]
        assert paired.sources[0].archive == new.sources[0].archive
        assert paired.sources[0].rules[0].codec.codec_id == pc.TEXT
        assert writer.owns({"profile_id": paired.profile_id})
        assert sum(len(v) for v in pc.LINKS.values()) == 24
        assert (new.profile_id, new.version) == c.PROFILE
        assert (old.profile_id, old.version) == c.v.PROFILE
        assert len(new.sources) == 6 and new.sources[1:] == old.sources[1:]
        assert new.sources[0].archive.codec_id == c.ARCHIVE
        assert new.sources[0].rules[0].codec.codec_id == c.TEXT
        assert new.sources[0].sha256 == c.sn.STOCK
        assert writer.owns({"profile_id": new.profile_id})
        catalog = read_profile_catalog({"path": profile, "manifest": meta})
        assert catalog[new.profile_id]["version"] == new.version

    def test_stock_projection_metadata(self):
        # The synthetic fixture temporarily replaces its phase bucket.
        self.doCleanups()
        plans = [p for group in c.LAYOUTS.values() for p in group]
        assert len(plans) == 87
        assert [sum(len(p[i]) for p in plans) for i in [3, 4, 5, 6]] == [
            775,
            199,
            404,
            3,
        ]


    def test_paired_channels_keep_log_actor_and_reject_forgery(self):
        from plugins.vn_yeti_regista_voice86 import paired as pc
        from dataclasses import replace
        self.plan[5].clear()
        codec = pc.PairedScene()
        with patch.dict(pc.LINKS, {self.plan[2]: {self.extra: self.alias}}):
            doc = codec.parse(self.raw, c.CONFIG)
            row = next(x for x in doc.units if x.key == self.extra)
            assert row.speaker == "Local name"
            changed = codec.render(doc, {self.extra: "Updated"}, c.CONFIG)
            updated = codec.parse(changed, c.CONFIG)
            assert next(x.speaker for x in updated.units if x.key == self.extra) == row.speaker
            forged = replace(doc, units=tuple(replace(x, speaker="Bad") for x in doc.units))
            with self.assertRaises(FormatError):
                codec.render(forged, {}, c.CONFIG)
        with patch.dict(pc.LINKS, {self.plan[2]: {self.extra: "missing"}}):
            with self.assertRaises(FormatError):
                codec.parse(self.raw, c.CONFIG)
