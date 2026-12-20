# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic tests for the English DR2 profile."""
import struct
import pytest
from plugins.vn_agar_dr2 import plugin as dr
from scriptneko.sdk import GameAssetError, FormatError, encode_rgba_png, decode_png_rgba
from scriptneko.adapters.game_library_profile_selection import superseded_selections


def test_speaker_does_not_bleed_into_next_row():
    command = bytes.fromhex('70 00 02 00 70 21 01 70 02 00 00 70 02 00 01')
    data = bytes(16)+command
    assert dr.roles(data,len(data),2)=={0:(1,'explicit')}
    with pytest.raises(FormatError):
        dr.roles(data[:-1]+b'\x02',len(data),2)


def test_pak_controls_capacity_and_offsets():
    text = '<CLT 1>lamp<CLT>'
    payload = b'\xff\xfe'+text.encode('utf-16le')+bytes(2)
    raw = struct.pack('<3I',1,12,len(payload)+12)+payload
    codec = dr.PakLines()
    doc = codec.parse(raw,dr.PACK)
    key = doc.units[0].key
    assert codec.render(doc,{},dr.PACK)==raw
    new = text.replace('lamp','moon')
    assert codec.parse(codec.render(doc,{key:new},dr.PACK),dr.PACK).units[0].source==new
    for bad in (text.replace('1','2'),text+'x', 'bad\x00word'):
        with pytest.raises(FormatError):
            codec.render(doc,{key:bad},dr.PACK)
    with pytest.raises(FormatError):
        codec.parse(raw[:4]+bytes(4)+raw[8:],dr.PACK)


def test_sparse_nested_pixels_and_unknown_data():
    img = dr.nested.tg.HEADER.pack(0,0,2,0,0,0,0,0,1,1,24,0)+b'\x01\x02\x03'
    inner = struct.pack('<4I',3,16,0,20)+b'keep'+img
    raw = struct.pack('<2I',1,8)+inner
    codec = dr.nested.DeepImages()
    cfg = dr.nested.CONFIG
    doc = codec.decode(raw,cfg)
    key = doc.frames[0].frame_id
    assert key=='slot-00000-00002'
    assert codec.encode(doc,{},cfg)==raw
    pixel = b'\x0a\x0b\x0c\xff'
    png = encode_rgba_png(1,1,pixel)
    changed = codec.encode(doc,{key:png},cfg)
    assert changed==raw[:-3]+pixel[:3][::-1]
    assert decode_png_rgba(codec.decode(changed,cfg).frames[0].png)==(1,1,pixel)
    with pytest.raises(GameAssetError):
        codec.encode(doc,{'slot-00000-00001':png},cfg)
    with pytest.raises(GameAssetError):
        codec.decode(raw[:-1],cfg)


def test_suppress_only_same_pins_and_location():
    pins = frozenset((str(i),str(i)) for i in range(4))
    old = ('profile_danganronpa2_en:windows-1312489-en-verified-lin-graphics','1.5.0','root',pins)
    new = ('profile_danganronpa2_expanded:steam-413420-en','1.0.0','root',pins)
    assert superseded_selections({'a':old,'b':new},{})=={'a'}
    assert not superseded_selections({'a':old,'b':(*new[:2],'different',pins)},{})
    assert not superseded_selections({'a':old,'b':(*new[:3],frozenset())},{})
