# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256

import pytest

from plugins.vn_kirikiri.chrono_jotter_direct_ui import ChronoInterface, SYSTEM_KEYS
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_stock as stock


CONFIG = dict(encoding='utf-16-le', body='none', mode='system-string-en',
              variant='chrono-direct-interface-literals-v1')


def _rows():
    return [f'"{key}" => %[ japanese: "J", tchinese: "T", english: "Cmd{i} @1", schinese: "S" ],'
            for i, key in enumerate(sorted(SYSTEM_KEYS))]


def _raw(rows):
    return b'\xff\xfe' + '\r\n'.join(rows).encode('utf-16-le')


def test_chrono_en_system_roundtrip_and_pinning(monkeypatch):
    codec = ChronoInterface()
    raw = _raw(_rows())
    path = 'macro/systemstring.tjs'
    assert stock.binding('chrono', 'Data.xp3', path, raw) is None
    monkeypatch.setattr(stock, '_PROMPT_SHA256', sha256(raw).hexdigest())
    binding = stock.binding('chrono', 'Data.xp3', path, raw)
    assert binding.config == CONFIG
    assert stock.binding('chrono', 'Data.xp3', 'system/Menus.tjs', raw) is None
    assert stock.binding('chrono', 'face.xp3', path, raw) is None
    document = codec.parse(raw, CONFIG)
    assert [unit.source for unit in document.units] == [f'Cmd{i} @1' for i in range(4)]
    assert len(codec.parse(raw, dict(CONFIG, mode='system-string')).units) == 16
    assert codec.render(document, {u.key: u.source for u in document.units}, CONFIG) == raw
    targets = {u.key: u.source.replace('Cmd', 'Zażółć') for u in document.units}
    edited = codec.render(document, targets, CONFIG)
    assert edited == raw.replace('Cmd'.encode('utf-16-le'), 'Zażółć'.encode('utf-16-le'))
    assert [u.source for u in ChronoInterface().parse(edited, CONFIG).units] == list(targets.values())
    with pytest.raises(FormatError):
        codec.render(document, {document.units[0].key: 'No slot'}, CONFIG)


@pytest.mark.parametrize('bad', [
    _rows()[:-1], _rows() + _rows()[:1], [r.replace('japanese:', 'english:') for r in _rows()],
    [r.replace('english:', 'english: action() +') for r in _rows()],
    [r.replace('english:', 'english: "" +') for r in _rows()],
])
def test_chrono_en_system_rejects_nonliteral_or_ambiguous_prompt_tables(bad):
    with pytest.raises(FormatError):
        ChronoInterface().parse(_raw(bad), CONFIG)
