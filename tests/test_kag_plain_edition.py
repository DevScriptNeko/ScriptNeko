# SPDX-License-Identifier: GPL-3.0-only
"""Artificial KAG package with a non-editable member and two pinned header fields."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import kag_unicode, locale_xp3 as lc
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, PLAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_xp3 import fixture


def archive(monkeypatch):
    codec = XP3ArchiveCodec()
    data = b'*intro\r\n[wrap text="Good"]Good [wrap text="night"]night[r]\r\n'
    stock = fixture([('ui.ks', [(1, data)]), ('system.tjs', [(0, b'opaque test bytes')])],
                    flags=0x80000000)
    state = codec._parse(BytesIO(stock), metadata_only=True, variant=CHAIN_VARIANT)
    selected = replace(next(s for s in lc._KAG if s.title == 'soremata'),
                       signature=state.signature.hex(), digest=sha256(stock).hexdigest(),
                       size=len(stock), count=2)
    monkeypatch.setattr(lc, 'VARIANTS', {**lc.VARIANTS, selected.variant: selected})
    monkeypatch.setitem(lc._POINTER, 'soremata', int.from_bytes(stock[11:19], 'little'))
    monkeypatch.setitem(lc._TEXT_PATHS, sha256(b'ui.ks').hexdigest(), 'wrap')
    return codec, stock, {'variant': selected.variant}, data


def test_rebuild_keeps_flags_and_opaque_bytes(monkeypatch):
    codec, stock, cfg, text = archive(monkeypatch)
    source = BytesIO(stock)
    index = codec.inspect(source, cfg)
    member, = index.members
    assert member.name == 'ui.ks'
    with pytest.raises(GameAssetError):
        codec.read_member(source, index, 'member-000001', BytesIO(), cfg)
    with pytest.raises(GameAssetError):
        codec.inspect(source, {'variant': PLAIN_VARIANT})
    with pytest.raises(GameAssetError):
        codec.inspect(source, {'variant': CHAIN_VARIANT})
    settings = {'variant': kag_unicode.VARIANT, 'dialect': 'wrap'}
    doc = kag_unicode.parse(text, settings)
    modified = kag_unicode.render(doc, {doc.units[0].key: 'Gdańsk'}, settings)
    output = BytesIO()
    codec.rebuild(source, index, {member.key: BytesIO(modified)}, output, cfg)
    checked = codec.inspect(output, cfg)
    assert checked.state.records[1].raw == index.state.records[1].raw
    assert [r.flags for r in checked.state.records] == [0x80000000] * 2
    assert output.getvalue()[19:len(stock)] == stock[19:]
    result = BytesIO()
    codec.read_member(output, checked, member.key, result, cfg)
    assert result.getvalue() == modified
    second = BytesIO()
    codec.rebuild(output, checked, {}, second, cfg)
    assert second.getvalue() == output.getvalue()


def test_reject_stock_or_command_tampering(monkeypatch):
    codec, stock, cfg, text = archive(monkeypatch)
    source = BytesIO(stock)
    index = codec.inspect(source, cfg)
    altered = stock.replace(b'opaque test bytes', b'damaged test data')
    assert altered != stock and len(stock) == len(altered)
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(altered), cfg)
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {index.members[0].key: BytesIO(text.replace(b'*intro', b'*other'))},
                      BytesIO(), cfg)
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {'member-000001': BytesIO(b'edit')}, BytesIO(), cfg)
