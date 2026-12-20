# SPDX-License-Identifier: GPL-3.0-only
from unittest import TestCase

from plugins.vn_nosleep_msgpack.binary import pack_literal, string
from plugins.vn_nosleep_msgpack.somnium2 import speaker_links
from scriptneko.sdk import GameAssetError


def packed(value):
    if type(value) is int:
        if -32 <= value <= 127:
            return bytes((value & 255,))
        return b'\xce' + value.to_bytes(4, 'big')
    if type(value) is str:
        return string(value)
    if type(value) is dict:
        return bytes((0x80 + len(value),)) + b''.join(string(k) + packed(v) for k, v in value.items())
    return bytes((0x90 + len(value),)) + b''.join(packed(v) for v in value)


def sample(version=35, separator=(1, -1, -1, -1), actor='Ari'):
    header = b'\x82' + string('timeStamp') + b'\xd7\xff' + bytes(8) + string('version') + packed(version)
    rows = [(7, 1, -1, -1), separator, (7, 2, -1, -1), (18, -1, 2, -1),
            (23, 0, 2, 0), (8, -1, -1, -1)]
    instructions = string('codes') + bytes((0x90 + len(rows),)) + b''.join(packed(x) for row in rows for x in row)
    values = string('values') + packed(['Talk', actor, 'Scene:001_001'])
    method = b'\x82' + instructions + values
    body = b'\x81' + string('typeInfos') + b'\x81' + string('Scene') + b'\x81' + string('methods')
    body += b'\x81' + string('Start') + method
    return pack_literal(header) + pack_literal(body)


class Somnium2NativeLinksTests(TestCase):
    def test_explicit_v35_literal_actor_and_key(self):
        self.assertEqual(speaker_links(sample(), lambda: None), {('Scene', '001_001'): {'Ari'}})

    def test_incomplete_argument_sequence_is_not_assigned(self):
        self.assertEqual(speaker_links(sample(separator=(2, -1, -1, -1)), lambda: None), {})

    def test_other_native_script_version_is_rejected(self):
        with self.assertRaises(GameAssetError):
            speaker_links(sample(version=47), lambda: None)

    def test_blank_actor_is_left_unassigned(self):
        self.assertEqual(speaker_links(sample(actor='  '), lambda: None), {})
