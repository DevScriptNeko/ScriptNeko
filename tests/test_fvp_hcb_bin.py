# SPDX-License-Identifier: GPL-3.0-only
"""Independent owned fixtures for plain FVP paired text and BIN archives."""
from hashlib import sha256
from io import BytesIO
import struct
import unittest

from plugins.vn_fvp_plain.bin import CONFIG as BIN, FvpBin
from plugins.vn_fvp_plain.hcb_paired import HcbPaired, VARIANT
from scriptneko.sdk import FormatError, GameAssetError


def build_hcb(*, branch_to_mirror=False):
    body = bytearray(4)
    def u32(value):
        return struct.pack('<I', value)

    def call(address):
        return b'\x02' + u32(address)

    def text(value):
        raw = value.encode('cp932')
        return bytes((14, len(raw) + 1)) + raw + b'\0'

    actor = len(body)
    body += b'\x01\x03\0'
    name = len(body)
    body += text('Owned Actor') + b'\x08'
    name_slot = len(body) + 1
    body += call(0) + b'\x04'
    handler = len(body)
    body += b'\x01\x02\0\x04'
    struct.pack_into('<I', body, name_slot, handler)
    first = len(body)
    body += b'\x01\x04\0\x04'
    second = len(body)
    body += b'\x01\x04\0\x04'
    entry = len(body)
    body += b'\x01\x00\0' + call(actor)
    start = len(body)
    body += text('Owned~sample here.') + b'\x08\x08\x08' + call(first)
    mirror = len(body)
    body += text('Owned sample~here.') + b'\x08\x08\x08' + call(second) + b'\x04'
    if branch_to_mirror:
        body += b'\x07' + u32(mirror)
    end = len(body)
    tail = u32(entry) + b'owned tail'
    struct.pack_into('<I', body, 0, end)
    config = dict(variant=VARIANT, original_code_end=end, tail_sha256=sha256(tail).hexdigest(),
                  first_call=first, second_call=second, name_call=handler, speaker_sites=[[actor, name]])
    return bytes(body) + tail, config, start, mirror


def bin_fixture():
    contents = [b'owned first image', b'second source stays']
    names = b'own-a\0own-b\0'
    start = 8 + len(names) + 24
    header = struct.pack('<II6I', 2, len(names), 0, start, len(contents[0]),
                         6, start + len(contents[0]), len(contents[1])) + names
    return header + b''.join(contents), start


class FvpOwnedTests(unittest.TestCase):
    def test_hcb_layout_links_and_append_trampolines_preserve_positions(self):
        raw, config, first, second = build_hcb()
        codec = HcbPaired()
        doc = codec.parse(raw, config)
        unit, = doc.units
        self.assertEqual((unit.source, unit.speaker), ('Owned[[~1]]sample[[~2]]here.', 'Owned Actor'))
        self.assertEqual(codec.render(doc, {}, config), raw)
        with self.assertRaises(FormatError):
            codec.render(doc, {unit.key: 'Drops the marker.'}, config)
        out = codec.render(doc, {unit.key: 'New[[~1]]words[[~2]]there.'}, config)
        fresh, = codec.parse(out, config).units
        self.assertEqual((fresh.key, fresh.source, fresh.speaker), (unit.key, 'New[[~1]]words[[~2]]there.', unit.speaker))
        self.assertEqual((out[first], out[second]), (6, 6))
        end, = struct.unpack_from('<I', out)
        original_end = config['original_code_end']
        self.assertEqual(out[end:], raw[original_end:])
        self.assertIn(b'New~words there.', out[original_end:end])
        self.assertIn(b'New words~there.', out[original_end:end])

    def test_hcb_branch_into_mirror_does_not_admit_an_ambiguous_pair(self):
        raw, config, _, _ = build_hcb(branch_to_mirror=True)
        self.assertFalse(HcbPaired().parse(raw, config).units)

    def test_bin_rebuild_keeps_entire_original_payload_and_member_order(self):
        raw, start = bin_fixture()
        codec = FvpBin()
        source = BytesIO(raw)
        idx = codec.inspect(source, BIN)
        unchanged = BytesIO()
        codec.rebuild(source, idx, {}, unchanged, BIN)
        self.assertEqual(unchanged.getvalue(), raw)
        output = BytesIO()
        codec.rebuild(source, idx, {idx.members[0].key: BytesIO(b'new owned payload')}, output, BIN)
        rebuilt = output.getvalue()
        self.assertEqual(rebuilt[start:len(raw)], raw[start:])
        fresh = codec.inspect(output, BIN)
        self.assertEqual([m.name for m in fresh.members], ['own-a.hzc', 'own-b.hzc'])
        read = BytesIO()
        codec.read_member(output, fresh, fresh.members[0].key, read, BIN)
        self.assertEqual(read.getvalue(), b'new owned payload')
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, idx, {}, source, BIN)
