"""Owned v20 transport fixtures; no game content. SPDX-License-Identifier: GPL-3.0-only."""
from dataclasses import replace
from io import BytesIO
import unittest
import struct

from plugins.vn_unity_container.serialized import SerializedArchiveCodec
from plugins.vn_unity_container.seabed_serialized import SeaBedSerialized20, CONFIG
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_unity_serialized import fixture


class SeaBed20Tests(unittest.TestCase):
    def test_exact_native_noop_grow_and_fresh_preserve_opaque(self):
        raw, _, _ = fixture([(1, 28, b'owned pixels'), (2, 114, b'owned opaque behaviour')],
                            version=20, unity_version=CONFIG['unity_version'])
        codec = SeaBedSerialized20()
        index = codec.inspect(BytesIO(raw), CONFIG)
        for replacements in ({}, {index.members[0].key: BytesIO(b'new owned pixels' * 17)}):
            output = BytesIO()
            codec.rebuild(BytesIO(raw), index, replacements, output, CONFIG)
            fresh = codec.inspect(BytesIO(output.getvalue()), CONFIG)
            unchanged = BytesIO()
            codec.read_member(BytesIO(output.getvalue()), fresh, fresh.members[1].key, unchanged, CONFIG)
            self.assertEqual(unchanged.getvalue(), b'owned opaque behaviour')
            if not replacements:
                self.assertEqual(output.getvalue(), raw)
        with self.assertRaises(GameAssetError):
            SerializedArchiveCodec().inspect(BytesIO(raw), CONFIG)
        forged = replace(index, members=(replace(index.members[0], size=1), index.members[1]))
        with self.assertRaises(GameAssetError):
            codec.rebuild(BytesIO(raw), forged, {}, BytesIO(), CONFIG)

    def test_second_observed_patch_version_uses_identical_v20_contract(self):
        config = dict(CONFIG, unity_version='2019.2.14f1')
        raw, _, _ = fixture([(1, 28, b'owned second patch')], version=20, unity_version=config['unity_version'])
        codec = SeaBedSerialized20()
        index = codec.inspect(BytesIO(raw), config)
        output = BytesIO()
        codec.rebuild(BytesIO(raw), index, {}, output, config)
        self.assertEqual(output.getvalue(), raw)

    def test_other_engine_or_serialized_version_refused(self):
        codec = SeaBedSerialized20()
        for version, unity in ((21, CONFIG['unity_version']), (20, '2019.2.13f1')):
            raw, _, _ = fixture([(1, 28, b'owned')], version=version, unity_version=unity)
            with self.assertRaises(GameAssetError):
                codec.inspect(BytesIO(raw), {'variant': CONFIG['variant'], 'unity_version': unity})

    def test_public_transport_still_rejects_foreign_platform_target(self):
        raw, _, _ = fixture([(1,290,b'owned manifest')],version=22,unity_version='2021.1.7f1')
        changed = bytearray(raw)
        struct.pack_into('<i',changed,48+len('2021.1.7f1')+1,38)
        with self.assertRaises(GameAssetError):
            SerializedArchiveCodec().inspect(BytesIO(changed),dict(CONFIG,unity_version='2021.1.7f1'))
