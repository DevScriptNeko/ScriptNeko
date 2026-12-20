# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic regression fixtures for the Liar-soft profile codecs."""
from io import BytesIO
import struct

import pytest

from plugins.vn_liar_plain import gsc, lwg, wcg, xfl
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


def gsc_fixture():
    pool = b'\0Alice\0Hello\x1b\x1cworld\0'
    index = struct.pack('<3I', 0, 1, 7)
    first = struct.pack('<H7I', 81, 0, 0, 0, 0, 1, 2, 0)
    second = struct.pack('<H7I', 81, 0, 0, 0, 0, 0, 2, 0)
    code = first + second + struct.pack('<HI', 5, len(first) + len(second) + 6)
    tail = b'\0' * 9
    head = struct.pack('<9I', 36 + len(code) + len(index) + len(pool) + len(tail),
                       36, len(code), len(index), len(pool), 0, 0, 4, 1)
    return head + code + index + pool + tail


def test_gsc_updates_one_shared_message_reference_preserving_speaker_and_control():
    raw = gsc_fixture()
    codec = gsc.LiarGsc()
    document = codec.parse(raw, gsc.CONFIG)
    first, second = document.units
    assert (first.speaker, second.speaker, first.source) == ('Alice', None, f'Hello{gsc.MARKER}world')
    assert codec.render(document, {}, gsc.CONFIG) is raw
    with pytest.raises(FormatError, match='control sequences'):
        codec.render(document, {first.key: 'Missing mark'}, gsc.CONFIG)
    target = f'An edited{gsc.MARKER}test'
    changed = codec.render(document, {first.key: target}, gsc.CONFIG)
    fresh = codec.parse(changed, gsc.CONFIG)
    assert [u.source for u in fresh.units] == [target, second.source]
    assert [u.speaker for u in fresh.units] == ['Alice', None]
    assert changed[fresh.state.tail:] == raw[document.state.tail:]
    assert changed[fresh.state.pool:fresh.state.pool + document.state.tail - document.state.pool] == (
        raw[document.state.pool:document.state.tail])


def wcg_fixture():
    # More than 16,384 distinct RG and BA pairs exercises both escape paths.
    rgba = b''.join(bytes((i >> 8, i >> 8, i & 255, 255 ^ (i & 255))) for i in range(16512))
    return 128, 129, rgba


def test_wcg_palette_escape_alpha_and_edit_roundtrip():
    codec = wcg.LiarWcg()
    w, h, rgba = wcg_fixture()
    raw = wcg.pack(w, h, rgba, (201, 17))
    doc = codec.decode(raw, wcg.CONFIG)
    assert decode_png_rgba(doc.frames[0].png) == (w, h, rgba)
    assert codec.encode(doc, {'image': doc.frames[0].png}, wcg.CONFIG) is raw
    target = b'\xef' + rgba[1:]
    changed = codec.encode(doc, {'image': encode_rgba_png(w, h, target)}, wcg.CONFIG)
    assert wcg.unpack(changed) == (w, h, target, (201, 17))
    with pytest.raises(GameAssetError, match='plane bounds'):
        codec.decode(raw[:-1], wcg.CONFIG)


def test_lwg_preserves_layer_metadata_and_native_payload_on_replacement():
    pix = bytes((2, 4, 6, 8))
    raster = wcg.pack(1, 1, pix, (5, 33), magic=b'WG\x71\x02\x20\x00\x01\x00')
    entries = struct.pack('<iiBIIB', -4, 10, 8, 0, len(raster), 3) + b'abc'
    entries += struct.pack('<iiBIIB', 0, 0, 24, 0, 0, 3) + b'def'
    raw = struct.pack('<4s5I', b'LG\x01\x00', 40, 40, 2, 91, len(entries)) + entries
    raw += struct.pack('<I', len(raster)) + raster
    codec = lwg.LiarLwg()
    doc = codec.decode(raw, lwg.CONFIG)
    frame, = doc.frames
    assert decode_png_rgba(frame.png) == (1, 1, pix)
    target = bytes((9, 8, 7, 6))
    changed = codec.encode(doc, {frame.frame_id: encode_rgba_png(1, 1, target)}, lwg.CONFIG)
    assert changed[:33] == raw[:33]
    assert changed[41:24 + len(entries)] == raw[41:24 + len(entries)]
    assert changed[28 + len(entries):len(raw)] == raster
    assert decode_png_rgba(codec.decode(changed, lwg.CONFIG).frames[0].png) == (1, 1, target)


def test_xfl_writes_relative_replacement_offsets_without_overwriting_originals():
    native = gsc_fixture()
    names = [b'a.gsc', b'b.dat']
    directory = struct.pack('<32sII32sII', names[0], 0, len(native), names[1], len(native), 3)
    raw = struct.pack('<4sII', b'LB\x01\x00', len(directory), 2) + directory + native + b'xyz'
    codec = xfl.LiarXfl()
    source = BytesIO(raw)
    index = codec.inspect(source, xfl.CONFIG)
    output = BytesIO()
    codec.rebuild(source, index, {}, output, xfl.CONFIG)
    assert output.getvalue() == raw
    output = BytesIO()
    codec.rebuild(source, index, {index.members[1].key: BytesIO(b'changed')}, output, xfl.CONFIG)
    fresh = codec.inspect(output, xfl.CONFIG)
    view = BytesIO()
    codec.read_member(output, fresh, index.members[1].key, view, xfl.CONFIG)
    assert view.getvalue() == b'changed'
    assert output.getvalue()[12 + len(directory):len(raw)] == native + b'xyz'
