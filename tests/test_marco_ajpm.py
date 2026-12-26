# SPDX-License-Identifier: GPL-3.0-only
"""Entirely synthetic AJPM-A frame with one 16x16 MCU and a separate byte plane."""
import struct
import sys
import zlib
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest
import test_marco_xp3 as fixtures
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import marco_ajpm as ajpm
from plugins.vn_kirikiri import nora_atlas as jpeg
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError, decode_png_rgba

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_marco_ajpm as cli
finally:
    sys.path.pop(0)


def _template(plane=None):
    if plane is None:
        plane = bytes(range(240)) + bytes(16)
    z = zlib.compress(plane)
    q = bytes([2] * 64 + [4] * 64)
    prefix, (_, codes) = ajpm._shell(16, 16, q)
    enc = jpeg._Writer(codes)
    ref = jpeg._Writer(codes)
    for channel, dc in ((1, -8), (1, 16), (0, 3), (0, 8), (0, 20), (0, 9)):
        enc.block(channel, dc, [(0, 0)])
    for channel, dc in ((0, 3), (0, 8), (0, 20), (0, 9), (1, -8), (2, 16)):
        ref.block(channel, dc, [(0, 0)])
    if enc.count:
        enc.data.append(enc.pending << (8 - enc.count))
    color = bytes(enc.data) + bytes((-len(z) - len(enc.data)) % 4)
    header = struct.pack('<4s7IHHI', b'AJPM', 192 + len(z) + len(color), 0, 168, 1234, 1, 1, 60, 16, 15, 2)
    packet = struct.pack('<4sIIhhHHI', b'FRAM', 16 + len(z) + len(color), 0, 0, 0, 16, 16, len(z))
    return header + q + packet + z + color, prefix + ref.finish() + b'\xff\xd9'


def _pin(monkeypatch, raw):
    monkeypatch.setattr(ajpm, 'STOCK', {1: ajpm._Record(sha256(raw).hexdigest(), len(raw), 1, 60, 16, 15)})


def test_separate_padded_plane_and_exact_jpeg_coefficients(monkeypatch):
    raw, expected = _template()
    _pin(monkeypatch, raw)
    w, h, padded, (zdata, color) = ajpm._packet(raw, 1, 0)
    assert (w, h, padded) == (16, 15, 16)
    assert ajpm._plane(zdata, 256) == bytes(range(240)) + bytes(16)
    assert ajpm._to_jpeg(color, w, padded, raw[40:168]) == expected
    rgb, gray = ajpm.views(raw, 1, 0)
    assert decode_png_rgba(rgb)[2][3::4] == b'\xff' * 240
    assert decode_png_rgba(gray) == (16, 15, b''.join(bytes((v, v, v, 255)) for v in range(240)))


@pytest.mark.parametrize('bad', [
    (0, 0), (4, 0), (8, 1), (12, 232), (20, 2), (24, 0), (28, 120), (32, 32),
    (34, 16), (36, 1), (37, 1), (40, 0), (168, 0), (172, 0), (176, 1),
    (180, 1), (182, 1), (184, 32), (186, 32), (188, 0), (192, 0), (-1, 255),
])
def test_bad_structure_rejected_even_without_digest_check(monkeypatch, bad):
    raw = bytearray(_template()[0])
    offset, byte = bad
    assert raw[offset] != byte
    raw[offset] = byte
    _pin(monkeypatch, raw)
    with pytest.raises(GameAssetError):
        ajpm.views(bytes(raw), 1, 0)


@pytest.mark.parametrize('bad', [b'x' * 255, b'x' * 256, b'x' * 257, b'x' * 4096])
def test_bad_plane_length_or_nonzero_padding(monkeypatch, bad):
    raw, _ = _template(bad)
    _pin(monkeypatch, raw)
    with pytest.raises(GameAssetError):
        ajpm.views(raw, 1, 0)


@pytest.mark.parametrize('suffix', [b'junk', zlib.compress(b'')])
def test_extra_zlib_data_rejected(suffix):
    with pytest.raises(GameAssetError):
        ajpm._plane(zlib.compress(bytes(256)) + suffix, 256)


@pytest.mark.parametrize('member,frame', [(True, 0), (1, True), (2, 0), (1, 1), (1, -1), ('1', 0)])
def test_bad_member_or_frame(monkeypatch, member, frame):
    raw, _ = _template()
    _pin(monkeypatch, raw)
    with pytest.raises(GameAssetError):
        ajpm.views(raw, member, frame)


def test_digest_includes_unknown_field(monkeypatch):
    raw, _ = _template()
    _pin(monkeypatch, raw)
    with pytest.raises(GameAssetError):
        ajpm.views(raw[:16] + bytes(4) + raw[20:], 1, 0)


def test_two_png_exports_and_stock_protection(monkeypatch, tmp_path):
    raw, _ = _template()
    _pin(monkeypatch, raw)
    monkeypatch.setattr(fixtures, '_psb', lambda _: raw)
    data, template, _ = fixtures.archive(monkeypatch)
    data = data.replace('demo.scn'.encode('utf-16-le'), 'demo.amv'.encode('utf-16-le'))
    signature = XP3ArchiveCodec()._native_metadata(BytesIO(data), variant=CHAIN_VARIANT)[2].hex()
    slot = replace(template, path='data.xp3', locale='data', stories=0,
                   signature=signature, digest=sha256(data).hexdigest())
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    monkeypatch.setattr(cli, '_SLOT', slot)
    game = tmp_path / 'game'
    game.mkdir()
    original = game / slot.path
    original.write_bytes(data)
    (game / 'data.sig').write_bytes(b'signature')
    child = game / 'child'
    child.mkdir()
    for path in (game, child, child / '..', Path('child')):
        with pytest.raises(ValueError):
            cli.run(game, path, 1, 0)
    monkeypatch.setattr(cli.secrets, 'token_hex', lambda _: 'fixed')
    output, hashes = cli.run(game, tmp_path, 1, 0)
    assert output.parent == tmp_path and output != game
    assert sorted(p.name for p in output.iterdir()) == ['byte-plane.png', 'color-preview.png']
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in output.iterdir()} == hashes
    assert (output / 'byte-plane.png').read_bytes() == ajpm.views(raw, 1, 0)[1]
    with pytest.raises(OSError):
        cli.run(game, tmp_path, 1, 0)
    assert original.read_bytes() == data and (game / 'data.sig').read_bytes() == b'signature'
