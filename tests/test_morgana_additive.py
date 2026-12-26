# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from struct import pack

import pytest
from test_natsu_tlg import _flat
from plugins.vn_kirikiri import locale_xp3, morgana_additive as art, tlg5, tlg6
from scriptneko.sdk import GameAssetError


def _wrap(body):
    return tlg5.WRAPPED + pack('<I', len(body)) + body + tlg5.ADDALPHA


def test_pinned_member_and_additive_channels(monkeypatch):
    # Small independently generated image. Test geometry and hash checks separately.
    body = _flat(48, 24, 4)
    raw = _wrap(body)
    with pytest.raises(GameAssetError):
        art.read_rgb(raw)
    monkeypatch.setattr(art, 'WIDTH', 48)
    monkeypatch.setattr(art, 'HEIGHT', 24)
    monkeypatch.setattr(art, 'STOCK', sha256(raw).hexdigest())
    monkeypatch.setattr(art, 'STOCK_SIZE', len(raw))
    slot = next(s for s in locale_xp3._MORGANA_WINDOW if s.title == 'morgana' and s.locale == 'ja-window')
    assert art.approved(slot, art.PATH, raw)
    assert not art.approved(replace(slot, locale='ja-ui'), art.PATH, raw)
    assert not art.approved(replace(slot, digest='0'*64), art.PATH, raw)
    assert not art.approved(slot, 'other.tlg', raw)
    src = bytes(48 * 24 * 3)
    assert art.read_rgb(raw) == src and art.write_rgb(raw, src) == raw
    rgb = b'\x27\xa1\x40' + src[3:]
    edited = art.write_rgb(raw, rgb)
    art.verify_edit(raw, edited)
    assert art.read_rgb(edited) == rgb and art.write_rgb(raw, src) == raw
    image = tlg6.decode(body)
    tampered = image.copy()
    tampered[0, 0, 3] = 255
    for bad in (_wrap(tlg6.encode(body, image, tampered)), edited[:-1], edited + bytes(1)):
        with pytest.raises(GameAssetError):
            art.verify_edit(raw, bad)
    with pytest.raises(GameAssetError):
        art.write_rgb(edited, src)
    with pytest.raises(GameAssetError):
        art.write_rgb(raw, rgb + bytes(1))


@pytest.mark.parametrize('bad', [None, bytes(300), bytearray(80), _wrap(b'x'*100)])
def test_bad_streams(bad):
    with pytest.raises(GameAssetError):
        art.read_rgb(bad)
