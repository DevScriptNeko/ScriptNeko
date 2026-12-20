# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic source records only. No installation or game process needed."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from struct import pack_into, unpack_from

import unittest

from plugins.vn_yeti_regista_voice86 import voice86 as c
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_patches import root_double_inline_stock as writer
from scriptneko.sdk import FormatError, GameAssetError
from tests.profile_paths import plugin_path

ROOT = Path(__file__).resolve().parents[1]


def fixture(*, alias=False, paired=True):
    blob = bytearray(256)
    pack_into('<I', blob, 0, 4)
    for position, text in ((128, b'Local label'), (152, b'{Body}%N'), (180, b'Other')):
        blob[position:position+len(text)] = text
    if paired:
        pack_into('<BHHI', blob, 4, 0x86, 1, 0xffff, 128)
    pack_into('<BHHI', blob, 13, 0x86, 2, 42, 152)
    if alias:
        pack_into('<BHHI', blob, 22, 0x85, 0xffff, 0xffff, 152)
    pack_into('<BHHI', blob, 31, 0x45, 0xffff, 1, 180)
    ending = next(iter(c.sn.ENDINGS))
    blob[40:40+len(ending)] = ending
    return bytes(blob)


class RootDoubleTests(unittest.TestCase):
    def test_source_operands_and_reopen(self):
        for alias in (False, True):
            for paired in (False, True):
                with self.subTest(alias=alias, paired=paired):
                    self.check_reopen(alias, paired)

    def check_reopen(self, alias, paired):
        raw = fixture(alias=alias, paired=paired)
        adapter = c.VoiceScene()
        doc = adapter.parse(raw, c.CONFIG)
        assert len(doc.units) == 2 and adapter.render(doc, {}, c.CONFIG) == raw
        unit, = [u for u in doc.units if u.source == '{Body}%N']
        assert unit.speaker == ('Local label' if paired else None)
        assert unit.key.startswith('85-' if alias else '86-')
        text = '{Body}%N extra'
        moved = adapter.render(doc, {unit.key: text}, c.CONFIG)
        assert len(moved) % c.base.sn_compact.WINDOW == len(raw)
        if alias:
            assert unpack_from('<I', moved, 18) == unpack_from('<I', moved, 27)
        reread = adapter.parse(moved, c.CONFIG)
        assert reread.units == tuple(replace(u, source=text) if u == unit else u for u in doc.units)
        for invalid in ('', ' ', 'bad', '{Body}%N\u2603', 'a' * 2001):
            with self.assertRaises(FormatError):
                adapter.render(doc, {unit.key: invalid}, c.CONFIG)
        with self.assertRaises(FormatError):
            adapter.render(replace(doc, state='stale'), {}, c.CONFIG)
        with self.assertRaises(FormatError):
            adapter.render(doc, {'absent': text}, c.CONFIG)

    def test_no_arbitrary_direct_speaker(self):
        raw = bytearray(fixture())
        raw[13:19] = b'\x44\x0a\x00\xf4\x03\x59'
        with self.assertRaises(FormatError):
            c.VoiceScene().parse(bytes(raw), c.CONFIG)
        with self.assertRaises(GameAssetError):
            c.VoiceArchive().inspect(BytesIO(b''), c.CONFIG)

    def test_stock_profile_revision_and_catalog(self):
        root = plugin_path(ROOT / 'plugins', 'profile_root_double_native')
        owner = json.loads((root / 'plugin.json').read_bytes())
        profiles = read_profile_bundle(root, owner)
        current = profiles[-3]
        assert (current.profile_id, current.version) == c.PROFILE
        assert profiles[-4].version == '1.4.0'
        assert current.sources[1:] == profiles[-4].sources[1:]
        assert current.sources[0].archive.codec_id == c.ARCHIVE
        assert current.sources[0].rules[0].codec.codec_id == c.TEXT
        assert current.sources[0].sha256 == c.sn.STOCK
        assert writer.owns({'profile_id': current.profile_id})
        catalog = read_profile_catalog({'path': root, 'manifest': owner})
        assert catalog[current.profile_id]['version'] == current.version
        provider = plugin_path(ROOT / 'plugins', 'vn_yeti_regista_voice86')
        metadata = json.loads((provider / 'plugin.json').read_bytes())
        assert metadata['formats'][0] == c.TEXT and metadata['archive_codecs'][0] == c.ARCHIVE

    def test_providers_resolve_for_all_six_sources(self):
        from types import SimpleNamespace
        from plugin_manifest import validate_manifest
        from plugins.vn_cri_root_double import plugin as graphics
        from plugins.vn_yeti_regista_voice86 import plugin as text
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.game_assets.workspace import profile_capabilities

        parent = plugin_path(ROOT / 'plugins', 'profile_root_double_native')
        engine = plugin_path(ROOT / 'plugins', 'vn_yeti_regista_voice86')
        manifest = json.loads((parent / 'plugin.json').read_bytes())
        validate_manifest(manifest)
        validate_manifest(json.loads((engine / 'plugin.json').read_bytes()))
        revisions = read_profile_bundle(parent, manifest)[-3:]
        assets, formats = GameAssetRegistry(), FormatRegistry()
        context = SimpleNamespace(register_archive_codec=assets.register_archive_codec,
                                  register_image_codec=assets.register_image_codec,
                                  register_format=formats.register)
        graphics.setup(context)
        text.setup(context)
        for profile in revisions:
            assert profile_capabilities(profile, assets, formats) == {'read': True, 'write': True, 'reason': None}

