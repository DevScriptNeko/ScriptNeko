# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic fixed-layout UI tests, no original Collage scripts."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_collage_ui as ui
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag


CFG = {'variant': 'kag-unicode-v1', 'dialect': 'collage-ui'}


def _sample():
    rows = ['; control'] * 510
    slots = []
    for row, col, tail in ui._FIELDS:
        mark = "'" if row == 135 else '"'
        suffix = ' ' * tail
        rows[row - 1] = 'x = '.rjust(col - 1) + mark + '{}' + suffix + mark + ';'
        slots.append(f'Item {row}')
    return '\r\n'.join(rows), slots


@pytest.fixture
def reviewed(monkeypatch):
    pattern, slots = _sample()
    layout = pattern.format(*(['\0'] * 14))
    monkeypatch.setattr(ui, '_LAYOUTS', {sha256(layout.encode()).hexdigest()})
    return pattern.format(*slots).encode('cp932')


@pytest.mark.parametrize('word', ['Menu', '項目', 'Zażółć'])
def test_collage_ui_only_visible_literals_and_preserved_suffixes(reviewed, word):
    codec = KagScenario()
    codec.validate_config(CFG)
    d = codec.parse(reviewed, CFG)
    assert len(d.units) == 14 and all(not u.speaker for u in d.units)
    assert codec.render(d, {u.key: u.source for u in d.units}, CFG) == reviewed
    edits = {u.key: f'{word} {u.order}' for u in d.units}
    rendered = codec.render(d, edits, CFG)
    expected = _sample()[0].format(*edits.values())
    if word == 'Zażółć':
        assert rendered == BOM_UTF16_LE + expected.encode('utf-16-le')
    else:
        assert rendered == expected.encode('cp932')
    assert [u.source for u in KagScenario().parse(rendered, CFG).units] == list(edits.values())
    with pytest.raises(FormatError):
        codec.render(replace(d, units=d.units[::-1]), edits, CFG)


@pytest.mark.parametrize(('row', 'target'), [
    (135, "X' + f() + '"), (101, 'X" + f() + "'), (101, 'abc\\'), (121, 'X\nY'),
    (441, '[endmacro]'), (510, 'x' * 129), (330, 'a\0b'), (510, ' '),
    (330, '&code'), (344, '%code'), (359, '$' + '{code}'), (475, chr(96) + 'code'),
])
def test_collage_ui_rejects_escaping_or_new_commands(reviewed, row, target):
    codec = KagScenario()
    d = codec.parse(reviewed, CFG)
    with pytest.raises(FormatError):
        codec.render(d, {f'collage-ui-{row}': target}, CFG)


def test_scanner_requires_exact_collage_edition_and_bytes(reviewed, monkeypatch):
    edition = next(a for a in kiri_kag._ARCHIVES if a.digest.startswith('07732c55'))
    assert kiri_kag.binding(edition, 'rclick_tjs.ks', reviewed) is None
    monkeypatch.setitem(kiri_kag._COLLAGE_UI, (edition.digest, 'rclick_tjs.ks'), sha256(reviewed).hexdigest())
    binding = kiri_kag.binding(edition, 'rclick_tjs.ks', reviewed)
    assert binding.config == CFG
    assert kiri_kag.binding(edition, 'another.ks', reviewed).config != CFG
    with pytest.raises(FormatError):
        KagScenario().parse(reviewed.replace(b'; control', b'; changed', 1), CFG)
    with pytest.raises(FormatError):
        KagScenario().parse(reviewed.replace(b'Item 441 ', b'Item 441!', 1), CFG)
