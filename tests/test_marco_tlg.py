# SPDX-License-Identifier: GPL-3.0-only
"""Large foreground adapter, synthesis and tests without original images."""
from dataclasses import replace
import random
import struct
from types import SimpleNamespace

import pytest

from plugins.vn_kirikiri import marco_tlg, tlg5
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import kirikiri


CFG = {'variant': marco_tlg.VARIANT}


def _header(w, h, count=4, rows=4):
    return tlg5.RAW + bytes([count]) + struct.pack('<III', w, h, rows) + bytes(8)


def test_limited_to_reviewed_straight_alpha_layout():
    slot = SimpleNamespace(title='marco', path='fgimage.xp3', stories=0)
    other = SimpleNamespace(title='nora', path='fgimage.xp3', stories=0)
    for w, h in ((2048, 2048), (0, 2048), (5001, 2000), (5000, 4096), (2100, 4097)):
        assert not marco_tlg.candidate(_header(w, h))
    assert not marco_tlg.candidate(_header(2100, 2100, 3))
    assert not marco_tlg.candidate(_header(2100, 2100, rows=1))
    raw = _header(4096, 4096)
    assert marco_tlg.candidate(raw)
    for selected, path, expected in ((None, slot.path, False), (other, slot.path, False),
                                     (slot, 'data.xp3', False), (slot, slot.path, True)):
        bound = kirikiri.binding(path, 'test.tlg', raw, frozenset(), slot=selected)
        assert (bound.config == CFG) is expected
    for options in ({'marco': True}, {'marco': True, 'additive': True}, {'marco': True, 'pimg': True}, {}):
        with pytest.raises(GameAssetError):
            tlg5.decode(raw, **options)
    with pytest.raises(GameAssetError):
        tlg5.Tlg5OpaqueAdditive().validate_config(CFG)


def test_literal_fallback_and_cross_channel_history():
    rand = random.Random(12)
    slide, head = tlg5.Slide(), 0
    modes = set()
    for i in range(256):
        body = rand.randbytes(2100)
        if i % 2:
            body = body + bytes(2500 + i) + body[:i] + bytes(512 - i) + body[:i]
        mode, packed, head = marco_tlg._pack(body, head)
        assert len(packed) <= len(body)
        modes.add(mode)
        assert body == (slide.expand(packed, len(body)) if mode == 0 else packed)
    assert modes == {0, 1}


def test_deltas_match_portable_and_small_legacy_decoder(monkeypatch):
    width, height = 37, 17
    pixels = bytes(4 * width * 5) + random.Random(9).randbytes(4 * width * 12)
    native = marco_tlg._assemble(width, height, pixels)
    assert tlg5.decode(native).pixels == pixels
    monkeypatch.setattr(tlg5, '_array_backend', lambda: None)
    assert marco_tlg._assemble(width, height, pixels) == native
    assert tlg5.decode(native).pixels == pixels


@pytest.mark.parametrize('bad', [
    _header(1981, 4016, 3), _header(2048, 2048), _header(2140, 2000, rows=2),
    _header(4922, 4027)[:-1], tlg5.WRAPPED + _header(4922, 4027),
])
def test_bad_streams(bad):
    with pytest.raises(GameAssetError):
        tlg5.Tlg5Rgba().decode(bad, CFG)


def test_strips_replay_noop_and_edits(monkeypatch):
    # Exercise multiple strips with a small buffer on both Python backends.
    monkeypatch.setattr(tlg5, 'MAX_PIXELS', 16)
    monkeypatch.setattr(marco_tlg, '_MAX_FRAME', 24)
    src = bytes(4 * 8 * 7)
    raw = marco_tlg._assemble(8, 7, src)
    api = tlg5.Tlg5Rgba()
    doc = api.decode(raw, CFG)
    assert [f.frame_id for f in doc.frames] == ['rows-0-2', 'rows-3-5', 'rows-6-6']
    assert api.encode(doc, {}, CFG) == raw
    assert api.encode(doc, {f.frame_id: f.png for f in doc.frames}, CFG) == raw
    changed = random.Random(99).randbytes(32)
    result = api.encode(doc, {'rows-6-6': encode_rgba_png(8, 1, changed)}, CFG)
    assert marco_tlg.verify_edit(raw, result) is None
    fresh = api.decode(result, CFG)
    assert fresh.frames[:2] == doc.frames[:2]
    assert decode_png_rgba(fresh.frames[2].png)[2] == changed
    for bad in ({'rows-6-6': doc.frames[0].png}, {'image': doc.frames[0].png}, {'rows-3-5': b''}):
        with pytest.raises(GameAssetError):
            api.encode(doc, bad, CFG)
    with pytest.raises(GameAssetError):
        api.encode(replace(doc, frames=tuple(reversed(doc.frames))), {}, CFG)
    with pytest.raises(GameAssetError):
        marco_tlg.verify_edit(raw, result + b'\0')
    with pytest.raises(GameAssetError):
        marco_tlg.verify_edit(raw, marco_tlg._assemble(7, 8, src))
    with pytest.raises(GameAssetError):
        tlg5.decode(raw)
    monkeypatch.setattr(tlg5, 'MAX_BYTES', 33)
    with pytest.raises(GameAssetError):
        marco_tlg._assemble(8, 7, changed * 7)


def test_unchanged_projection_proof_is_thread_local_and_consumed_once(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    monkeypatch.setattr(tlg5, 'MAX_PIXELS', 16)
    raw = marco_tlg._assemble(8, 7, bytes(4 * 8 * 7))
    with patch.object(tlg5, 'decode', wraps=tlg5.decode) as observed:
        doc = marco_tlg.decode(raw)
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(marco_tlg.encode, doc, {}).result() == raw
        assert observed.call_count == 2
        assert marco_tlg.encode(doc, {}) == raw
        assert observed.call_count == 2
        assert marco_tlg.encode(doc, {}) == raw
        assert observed.call_count == 3


@pytest.mark.parametrize('field', ['frame_id', 'png', 'state', 'raw', 'document', 'order'])
def test_noop_proof_checks_every_frame_and_native_bytes(monkeypatch, field):
    monkeypatch.setattr(tlg5, 'MAX_PIXELS', 16)
    monkeypatch.setattr(marco_tlg, '_MAX_FRAME', 24)
    doc = marco_tlg.decode(marco_tlg._assemble(8, 7, bytes(4 * 8 * 7)))
    if field == 'raw':
        doc = replace(doc, raw=marco_tlg._assemble(8, 7, bytes([1]) * (4 * 8 * 7)))
    elif field == 'document':
        doc = replace(doc, state=1)
    elif field == 'order':
        doc = replace(doc, frames=doc.frames[::-1])
    else:
        value = {'png': encode_rgba_png(8, 1, bytes([1]) * 32), 'state': 1, 'frame_id': 'other'}[field]
        # Also cover a mutated frozen object, which identity checks miss.
        object.__setattr__(doc.frames[-1], field, value)
    with pytest.raises(GameAssetError):
        marco_tlg.encode(doc, {})
