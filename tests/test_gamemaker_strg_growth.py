# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack, pack_into, unpack_from
import pytest
from scriptneko.sdk import GameAssetError, encode_rgba_png
from plugins.vn_gamemaker_txtr.growing_archive import GrowingArchive8, VARIANT
from plugins.vn_gamemaker_txtr.strg_growth import rebuild, strings


def fixture(string_count=2):
    raw = bytearray(b'FORM' + bytes(4))
    def chunk(name, data):
        at = len(raw); raw.extend(name + pack('<I', len(data)) + data); return at
    gen = bytearray(60); gen[1] = 15; pack_into('<4I', gen, 44, 1, 0, 0, 505)
    chunk(b'GEN8', gen); chunk(b'SOND', pack('<I', 0)); chunk(b'CODE', b'owned opaque instruction bytes and metadata')
    start = len(raw) + 8; body = bytearray(pack('<I', string_count) + bytes(string_count * 4))
    values = (b'Original story prose.', b'Unchanged native identifier') if string_count == 2 else tuple(b'owned-native-' + str(i).encode() for i in range(string_count - 1)) + (b'[VAR:NF_Default]Owned native story prose.',)
    for i, value in enumerate(values):
        pack_into('<I', body, 4 + i * 4, start + len(body)); body.extend(pack('<I', len(value)) + value + b'\0')
    chunk(b'STRG', body)
    start = len(raw) + 8; body = bytearray(pack('<I', 2) + bytes(24))
    for i in range(2):
        descriptor = start + 12 + i * 8; pack_into('<I', body, 4 + i * 4, descriptor)
        body.extend(bytes((-(start + len(body))) % 128)); image = start + len(body)
        pack_into('<II', body, descriptor - start, 0, image)
        body.extend(encode_rgba_png(8, 8, bytes((80 * i, 60, 90, 255)) * 64))
    body.extend(bytes((-(start + len(body))) % 4)); chunk(b'TXTR', body); chunk(b'AUDO', pack('<I', 0)); pack_into('<I', raw, 4, len(raw) - 8)
    return bytes(raw)


def test_strg_append_native_ids_old_string_bodies_and_repeated_growth():
    raw = fixture(); codec = GrowingArchive8(); idx = codec.inspect(BytesIO(raw), {'variant': VARIANT}); old = strings(raw, idx)
    assert rebuild(raw, {}, selected_ids=(0,)) == raw
    changed = rebuild(raw, {0: 'Owned translation 日本語, longer than the original.'.encode()}, selected_ids=(0,))
    fresh = codec.inspect(BytesIO(changed), {'variant': VARIANT}); now = strings(changed, fresh)
    assert len(changed) > len(raw) and (len(changed) - len(raw)) % 128 == 0
    assert now[0][1] == 'Owned translation 日本語, longer than the original.'.encode() and now[1] == old[1]
    old_pointer, old_value = old[0]
    assert changed[old_pointer:old_pointer + 5 + len(old_value)] == raw[old_pointer:old_pointer + 5 + len(old_value)]
    assert [m.state.digest for m in fresh.members] == [m.state.digest for m in idx.members]
    again = rebuild(changed, {0: b'Another native edit'}, selected_ids=(0,))
    last = codec.inspect(BytesIO(again), {'variant': VARIANT})
    assert strings(again, last)[0][1] == b'Another native edit'
    assert again[old_pointer:old_pointer + 5 + len(old_value)] == raw[old_pointer:old_pointer + 5 + len(old_value)]


def test_strg_unknown_identity_invalid_utf8_and_native_extent_fail_closed():
    raw = fixture()
    for changes, selected in [({1: b'No'}, (0,)), ({0: b'bad\0value'}, (0,)), ({0: b'\xff'}, (0,)), ({True: b'Bad'}, (0,)), ({}, (900,))]:
        with pytest.raises(GameAssetError): rebuild(raw, changes, selected_ids=selected)
    bad = bytearray(raw); pack_into('<I', bad, 4, len(bad))
    with pytest.raises(GameAssetError): rebuild(bytes(bad), {0: b'Edited'}, selected_ids=(0,))
