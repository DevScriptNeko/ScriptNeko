# SPDX-License-Identifier: GPL-3.0-only
from struct import pack
from dataclasses import replace
import pytest
from plugins.vn_liar_plain.psd_layers import StockPsdLayers, CONFIG
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def sample(count=2):
    header = pack('>4sH6xHIIHHII', b'8BPS', 1, 4, 1, 2, 8, 3, 0, 0)
    record = (pack('>4iH', 0, 0, 1, 2, 4)
              + b''.join(pack('>hI', channel, 4) for channel in (0,1,2,-1))
              + b'8BIMnorm' + bytes([255,0,0,0]) + pack('>I',12) + bytes(12))
    planes = b''.join(pack('>HBB', 0, n, 255-n) for n in range(4*count))
    payload = pack('>h', count) + record*count + planes
    return header + pack('>II', len(payload)+8, len(payload)) + payload + bytes(4) + bytes(10)


def test_auxiliary_layers_are_independent():
    c = StockPsdLayers()
    raw = sample()
    doc = c.decode(raw, CONFIG)
    assert c.encode(doc, {}, CONFIG) == raw
    png = encode_rgba_png(2, 1, bytes(range(8)))
    changed = c.encode(doc, {'layer-1': png}, CONFIG)
    assert raw[-14:] == changed[-14:]
    first, second = c.decode(changed, CONFIG).frames
    assert first == doc.frames[0]
    assert decode_png_rgba(second.png) == (2,1,bytes(range(8)))


def test_auxiliary_psd_rejects_malformed_edits():
    c = StockPsdLayers()
    doc = c.decode(sample(), CONFIG)
    for raw in (sample(26), sample()[:48], b''):
        with pytest.raises(GameAssetError):
            c.decode(raw, CONFIG)
    for edits in ({'layer-2':doc.frames[0].png}, {'layer-1':encode_rgba_png(1,1,bytes(4))}):
        with pytest.raises(GameAssetError):
            c.encode(doc, edits, CONFIG)
    with pytest.raises(GameAssetError):
        c.encode(replace(doc,frames=()), {}, CONFIG)
