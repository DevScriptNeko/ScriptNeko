# SPDX-License-Identifier: GPL-3.0-only
"""Test the UI extension without binary assets from any game."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from struct import pack

from PIL import Image
import pytest

from plugins.vn_kirikiri import locale_xp3, marco_ui
from plugins.vn_kirikiri.seven_days_jpeg import SevenDaysJpeg, header
from plugins.vn_kirikiri.seven_days_layer_codec import SevenDaysLayers
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import kiri_locales, kirikiri


def _cursor(icon=False):
    w, h = (37, 34) if icon else (32, 32)
    count = 4 * w * h
    plane = bytearray(count)
    plane[0:4] = b'\x03\x02\x01\xff'
    plane[-4:] = b'\x10\x20\x30\x7f'
    mask = bytearray(((w + 31) // 32) * h * 4)
    for row in range(h):
        for x in range(w):
            if (row, x) not in ((0, 0), (h - 1, w - 1)):
                mask[row * ((w + 31) // 32) * 4 + x // 8] |= 128 >> (x % 8)
    desc = (1, 1, 32) if icon else (2, 15, 0)
    dpi = 2835 if icon else 0
    return (pack('<HHHBBBBHHII', 0, desc[0], 1, w, h, 0, 0, *desc[1:], 40 + count + len(mask), 22)
            + pack('<IiiHHIIiiII', 40, w, h * 2, 1, 32, 0, count if icon else 0, dpi, dpi, 0, 0)
            + plane + mask)


@pytest.mark.parametrize('icon', [False, True])
def test_cursor_orientation_noop_mask_and_hotspot(icon):
    raw = _cursor(icon)
    api = SevenDaysLayers()
    cfg = marco_ui.CURSOR
    doc = api.decode(raw, cfg)
    frame, = doc.frames
    w, h, rgba = decode_png_rgba(frame.png)
    assert rgba[(w - 1) * 4:w * 4] == b'\x30\x20\x10\x7f'
    assert rgba[-w * 4:4 - w * 4] == b'\x01\x02\x03\xff'
    assert api.encode(doc, {}, cfg) == raw
    assert api.encode(doc, {'cursor': frame.png}, cfg) == raw
    target = b'\x12\x34\x56\x80' * w * h
    changed = api.encode(doc, {'cursor': encode_rgba_png(w, h, target)}, cfg)
    assert changed[:62] == raw[:62] and not any(changed[62 + len(target):])
    assert marco_ui.verify_cursor(raw, changed) is None
    assert decode_png_rgba(api.decode(changed, cfg).frames[0].png) == (w, h, target)
    with pytest.raises(GameAssetError):
        api.encode(doc, {'cursor': encode_rgba_png(1, 1, target[:4])}, cfg)
    with pytest.raises(GameAssetError):
        marco_ui.verify_cursor(raw, _cursor(not icon))


@pytest.mark.parametrize('offset', [0, 2, 4, 6, 8, 10, 12, 14, 18, 22, 30, 34, 36, 38, 42, -1])
def test_corrupt_cursor_and_invalid_mask(offset):
    raw = bytearray(_cursor())
    raw[offset] ^= 1
    with pytest.raises(GameAssetError):
        marco_ui.cursor(bytes(raw))


def test_cursor_requires_separate_source_variant():
    new = locale_xp3.VARIANTS['plain-marco-data-ui-v1']
    old = locale_xp3.VARIANTS['plain-marco-data-v1']
    assert new.digest == old.digest and new.signature == old.signature
    assert old in locale_xp3.SLOTS and new not in locale_xp3.SLOTS
    for slot, selected in ((new, True), (old, False)):
        assert locale_xp3.projected('test.cur', slot) is selected
        assert kirikiri.member_candidate(slot.path, 'test.cur', slot=slot) is selected
        bound = kirikiri.binding(slot.path, 'test.cur', _cursor(), frozenset(), slot=slot)
        assert bool(bound) is selected
    body = CodecRef('vn_kirikiri:seven-days-psd-layer-rgba', '1.0.0', marco_ui.CURSOR)
    source = GameSource(new.path, CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': new.variant}),
                        (GameAssetRule('*.cur', 'image', body),), new.digest)
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([replace(source, archive=replace(source.archive, config={'variant': old.variant}))])


def test_thumbnail_exact_metadata_and_bounded_stream(monkeypatch):
    stream = BytesIO()
    with Image.new('RGB', (288, 162), 'white') as image:
        image.save(stream, format='JPEG', quality=100, subsampling=0)
    coding = header(stream.getvalue())[1]
    app = b'\xff\xe1\x00\x06DEMO'
    raw = coding[:2] + app + coding[2:]
    monkeypatch.setattr(marco_ui, '_APP_SIZE', len(app))
    monkeypatch.setattr(marco_ui, '_APP', sha256(app).hexdigest())
    monkeypatch.setattr(marco_ui, 'stock_thumb', lambda b: b == raw)
    api = SevenDaysJpeg()
    cfg = api.marco_ui_config(raw)
    assert cfg == marco_ui.THUMB
    doc = api.decode(raw, cfg)
    assert api.encode(doc, {}, cfg) == raw
    assert api.encode(doc, {'image': doc.frames[0].png}, cfg) == raw
    pixels = b'\0\0\0\xff' * (288 * 162)
    edited = api.encode(doc, {'image': encode_rgba_png(288, 162, pixels)}, cfg)
    assert edited != raw and edited[:2 + len(app)] == raw[:2 + len(app)]
    assert decode_png_rgba(api.decode(edited, cfg).frames[0].png)[2] == pixels
    assert marco_ui.verify_thumb(raw, edited) is None
    for invalid in (edited[:9] + b'X' + edited[10:], edited[:-1], edited + edited,
                    edited[:-2] + app + edited[-2:], edited[:30] + b'JUNK' + edited[34:]):
        with pytest.raises(GameAssetError):
            api.decode(invalid, cfg)
    with pytest.raises(GameAssetError):
        api.encode(doc, {'image': encode_rgba_png(288, 162, bytes(len(pixels)))}, cfg)
