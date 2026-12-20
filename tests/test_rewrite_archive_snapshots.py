"""Derived metadata cannot redirect edits; every fixture here is owned."""
from dataclasses import replace
from io import BytesIO
import unittest

from scriptneko.sdk import GameAssetError
from plugins.vn_agar.archive import AgarWadCodec
from plugins.vn_bgi.archive import BgiArc20Codec
from plugins.vn_hunex.archive import HunexHfaCodec
from plugins.vn_reallive.archive import SeenArchiveCodec
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from test_rewrite_agar import fixture as agar, CONFIG as AGAR
from test_rewrite_bgi_archive import fixture as bgi, CONFIG as BGI
from test_rewrite_hfa import fixture as hfa, CONFIG as HFA
from test_rewrite_seen import fixture as seen, CONFIG as SEEN
from test_rewrite_xp3 import fixture as xp3, CONFIG as XP3


def member_state(index, value):
    members = (replace(index.members[0], state=value), *index.members[1:])
    return replace(index, members=members, state=replace(index.state, members=members))


class CanonicalArchiveSnapshotTests(unittest.TestCase):
    def fixtures(self):
        return ((AgarWadCodec(), agar(), AGAR, 'field_position'),
                (BgiArc20Codec(), bgi(), BGI, 'ordinal'),
                (HunexHfaCodec(), hfa(), HFA, 'ordinal'),
                (SeenArchiveCodec(), seen(), SEEN, None))

    def refused(self, codec, source, index, config, *, read=False):
        original, output = source.getvalue(), BytesIO()
        with self.assertRaises(GameAssetError) as caught:
            if read:
                codec.read_member(source, index, index.members[0].key, output, config)
            else:
                codec.rebuild(source, index, {index.members[0].key: BytesIO(b'owned edit')}, output, config)
        self.assertEqual(caught.exception.code, 'index')
        self.assertEqual(output.getvalue(), b'')
        self.assertEqual(source.getvalue(), original)

    def test_private_record_can_neither_redirect_write_slot_nor_member_read(self):
        for codec, raw, config, field in self.fixtures():
            with self.subTest(codec=codec.codec_id):
                source = BytesIO(raw)
                index = codec.inspect(source, config)
                first, second = index.members[:2]
                state = (replace(first.state, **{field: getattr(second.state, field)})
                         if field else (second.state[0], first.state[1]))
                self.refused(codec, source, member_state(index, state), config)
                state = (replace(first.state, offset=second.state.offset)
                         if field else (first.state[0], second.state[1]))
                self.refused(codec, source, member_state(index, state), config, read=True)

    def test_equal_float_is_not_a_canonical_native_integer(self):
        for codec, raw, config, field in self.fixtures():
            with self.subTest(codec=codec.codec_id):
                source = BytesIO(raw)
                index = codec.inspect(source, config)
                first = index.members[0]
                state = (replace(first.state, **{field: float(getattr(first.state, field))})
                         if field else (float(first.state[0]), first.state[1]))
                self.refused(codec, source, member_state(index, state), config)

    def test_xp3_unknown_flag_cannot_be_cleared_in_private_snapshot(self):
        codec, source = XP3ArchiveCodec(), BytesIO(xp3(unknown=True))
        index = codec.inspect(source, XP3)
        self.assertTrue(index.state.unknown)
        forged = replace(index, state=replace(index.state, unknown=False))
        self.refused(codec, source, forged, XP3)

    def test_xp3_member_state_is_checked_despite_sdk_compare_false(self):
        codec = XP3ArchiveCodec()
        source = BytesIO(xp3([('first.bin', [(0, b'ABCD')]), ('last.bin', [(0, b'EFGH')])]))
        index = codec.inspect(source, XP3)
        forged = member_state(index, index.members[1].state)
        # SDK public equality intentionally excludes implementation-private state.
        self.assertEqual(forged.members[0], index.members[0])
        self.refused(codec, source, forged, XP3, read=True)


if __name__ == '__main__':
    unittest.main()
