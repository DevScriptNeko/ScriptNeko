# SPDX-License-Identifier: GPL-3.0-only
"""Independent changes, native readback and stock-only editing of AJPM-A frames."""
import struct
import sys
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest
import test_marco_ajpm as samples
import test_marco_xp3 as fixtures
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import marco_ajpm as aj
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_marco_frames as cli
finally:
    sys.path.pop(0)


def _stock(monkeypatch, n=1):
    raw = samples._template()[0]
    if n > 1:
        raw = bytearray(raw)
        for i in range(1, n):
            raw.extend(raw[168:176] + struct.pack('<I', i) + raw[180:struct.unpack_from('<I', raw, 4)[0]])
        struct.pack_into('<I', raw, 4, len(raw))
        struct.pack_into('<I', raw, 20, n)
        raw = bytes(raw)
    samples._pin(monkeypatch, raw)
    monkeypatch.setattr(aj, 'STOCK', {1: replace(aj.STOCK[1], count=n)})
    return raw


def _png(color=b'\x37\x37\x37\xff'):
    return encode_rgba_png(16, 15, color * 240)


def test_separate_color_and_plane_changes_on_three_frames(monkeypatch):
    raw = _stock(monkeypatch, 3)
    rgb, gray = aj.views(raw, 1, 0)
    assert aj.rebuild(raw, 1, {0: (rgb, gray), 1: (None, gray), 2: (rgb, None)}) == raw
    assert aj.rebuild(raw, 1, {}) == raw
    new = aj.rebuild(raw, 1, {0: (None, _png()), 2: (_png(b'\xff\x33\x22\xff'), None)})
    assert aj.verify_edit(raw, new) == (0, 2)
    assert new[8:168] == raw[8:168] and struct.unpack_from('<I', new, 4)[0] == len(new)
    assert aj.read_back(raw, new, 1, 0) == (rgb, _png())
    assert aj.read_back(raw, new, 1, 1) == (rgb, gray)
    x, y = aj.read_back(raw, new, 1, 2)
    assert y == gray and x != rgb
    assert decode_png_rgba(x)[2][0] > 225
    assert aj._layout(raw, aj.STOCK[1], 2)[3][0] == aj._layout(new, aj.STOCK[1], 2)[3][0]
    with pytest.raises(GameAssetError):
        aj.rebuild(new, 1, {})


@pytest.mark.parametrize('bad', [
    {True: (None, None)}, {-1: (None, None)}, {1: (_png(), None)}, {0: (_png(),)},
    {0: (None, None)}, {0: (None, _png(b'\x01\x02\x03\xff'))}, {0: (b'', None)},
    {0: (_png(b'\x01\x01\x01\xfe'), None)}, {0: (None, _png(b'\x01\x01\x01\x00'))},
    {0: (encode_rgba_png(1, 1, bytes(4)), None)}, {0: (bytearray(_png()), None)}, [],
])
def test_bad_changes(monkeypatch, bad):
    with pytest.raises(GameAssetError):
        aj.rebuild(_stock(monkeypatch), 1, bad)


@pytest.mark.parametrize('offset', [0, 4, 8, 16, 24, 36, 40, 100, 168, 172, 176, 180, 184, 188, 192, -1])
def test_header_padding_and_payload_checks(monkeypatch, offset):
    raw = _stock(monkeypatch)
    new = bytearray(aj.rebuild(raw, 1, {0: (_png(), _png())}))
    new[offset] ^= 1
    with pytest.raises(GameAssetError):
        aj.verify_edit(raw, bytes(new))


def test_empty_or_modified_copy_rejected(monkeypatch):
    raw = _stock(monkeypatch)
    with pytest.raises(GameAssetError):
        aj.verify_edit(raw, bytes(168))
    with pytest.raises(GameAssetError):
        aj.verify_edit(raw, raw + b'junk')
    with pytest.raises(GameAssetError):
        aj.rebuild_stream(raw, 1, (0, 0), lambda _: (None, _png()))


def test_rebuild_fresh_xp3_and_preserve_installed_copy(tmp_path, monkeypatch):
    raw = _stock(monkeypatch)
    monkeypatch.setattr(fixtures, '_psb', lambda _: raw)
    data, template, _ = fixtures.archive(monkeypatch)
    data = data.replace('demo.scn'.encode('utf-16-le'), 'demo.amv'.encode('utf-16-le'))
    codec = XP3ArchiveCodec()
    signature = codec._native_metadata(BytesIO(data), variant=CHAIN_VARIANT)[2].hex()
    slot = replace(template, path='data.xp3', locale='data-frames', stories=0,
                   signature=signature, digest=sha256(data).hexdigest())
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    monkeypatch.setattr(loc, '_MARCO_FRAMES', slot)
    edits, game = tmp_path / 'edits', tmp_path / 'game'
    for folder in (edits, game):
        folder.mkdir()
    original = game / slot.path
    original.write_bytes(data)
    (game / 'data.sig').write_bytes(b'sig')
    with pytest.raises(ValueError):
        cli.run(game, tmp_path, edits)
    png = edits / '1-00-plane.png'
    png.write_bytes(aj.views(raw, 1, 0)[1])
    folder, report = cli.run(game, tmp_path, edits)
    assert report['changed_members'] == 0 and (folder / slot.path).read_bytes() == data
    png.write_bytes(_png())
    for bad in (game, edits):
        with pytest.raises(ValueError):
            cli.run(game, bad, edits)
    folder, report = cli.run(game, tmp_path, edits)
    assert report['changed_frames'] == {'member-000001': (0,)}
    assert list(folder.iterdir()) == [folder / slot.path]
    buf = BytesIO((folder / slot.path).read_bytes())
    cfg = {'variant': slot.variant}
    idx = codec.inspect(buf, cfg)
    out = BytesIO()
    codec.read_member(buf, idx, 'member-000001', out, cfg)
    assert aj.read_back(raw, out.getvalue(), 1, 0)[1] == _png()
    assert original.read_bytes() == data and (game / 'data.sig').read_bytes() == b'sig'


@pytest.mark.parametrize('name', ['1-00-foo.png', '01-00-plane.png', '1-01-color.png', '1-00.PNG', '1-1-plane.png'])
def test_unexpected_files_rejected(tmp_path, monkeypatch, name):
    _stock(monkeypatch)
    (tmp_path / name).write_bytes(_png())
    with pytest.raises(ValueError):
        cli._edits(tmp_path)
