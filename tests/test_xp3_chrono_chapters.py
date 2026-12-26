# SPDX-License-Identifier: GPL-3.0-only
"""Only a page caption may change after the pinned Chrono label separator."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import chrono_chapters as pages
from plugins.vn_kirikiri.chrono_jotter_direct_ui import ChronoInterface
from plugins.vn_kirikiri.chrono_conditional_speakers import ChronoInterfaceRoles
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock as stock, kiri_locales, kirikiri

_PATH = 'scenario/1-1.ks'
_PREFIX = '; Test\r\n; A\r\n; B\r\n*anchor|'
_CALL = '@ibuki face="Test" 1="true"'
_HEADER = sha256(_PREFIX.encode()).hexdigest()
_KEY = 'ui-page-caption'


def _raw(caption='Harbor', *, command=_CALL, pad=0):
    text = _PREFIX + caption + '\r\n' + '; spacing\r\n' * (1546 + pad)
    text += command + '\r\nHello.[w]\r\n@selbutton text="Door"\r\n'
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture
def config(monkeypatch):
    raw = _raw()
    monkeypatch.setattr(pages, '_FIRST', _HEADER)
    monkeypatch.setattr(pages, '_HEADERS', frozenset((_HEADER,)))
    monkeypatch.setattr(pages, '_CALL', sha256(_CALL.encode()).hexdigest())
    monkeypatch.setitem(stock.CHRONO_PAGES, _PATH, sha256(raw).hexdigest())
    route = kirikiri.binding('Data.xp3', _PATH, raw, frozenset(), stock='chrono')
    assert route.config['mode'] == 'chapter'
    assert not kirikiri.binding('Data.xp3', _PATH, raw + b'X', frozenset(), stock='chrono')
    assert not kirikiri.binding('Data.xp3', _PATH, raw, frozenset(), stock='chrono-zh')
    return route.config


def test_simultaneous_dialogue_longer_title_and_choice_preserve_old_keys(config):
    raw = _raw()
    codec = ChronoInterfaceRoles()
    old = stock.chrono_display(_PATH).config
    prior = codec.parse(raw, old)
    assert codec.render(prior, {}, old) == raw
    assert len(prior.units) == 2 and all(u.speaker is None for u in prior.units)
    doc = codec.parse(raw, config)
    line, choice, page = doc.units
    assert line == replace(prior.units[0], speaker='ibuki')
    assert choice == prior.units[1] and choice.key == 'ui-0001' and choice.source == 'Door'
    assert (page.key, page.source, page.speaker) == (_KEY, 'Harbor', None)
    assert codec.render(doc, {u.key: u.source for u in doc.units}, config) == raw
    updates = {line.key: 'Dzień dobry.', page.key: 'Łódź – część 2', choice.key: 'Otwórz drzwi'}
    data = codec.render(doc, updates, config)
    expected = _raw(updates[page.key])
    for field in (line, choice):
        expected = expected.replace(field.source.encode('utf-16-le'), updates[field.key].encode('utf-16-le'))
    assert data == expected
    fresh = ChronoInterfaceRoles().parse(data, config)
    assert fresh.units == tuple(replace(u, source=updates[u.key]) for u in doc.units)
    assert codec.render(fresh, {u.key: u.source for u in doc.units}, config) == raw


@pytest.mark.parametrize('bad', [
    '', ' ', 'a' * 97, ' text', 'text ', '&expression', '＆expression', '%name', '*jump', 'New|Next',
    'New[eval]', 'New\nNext', 'New\rNext', 'New\tNext', 'New\u2028Next', 'New\x00', 'Text\\', 'x&f',
    'A@tag', 'A\ufeffB', 'Text\u202e',
])
def test_no_expressions_or_control_text(config, bad):
    codec = ChronoInterfaceRoles()
    with pytest.raises(FormatError):
        codec.parse(_raw(bad), config)
    with pytest.raises(FormatError):
        codec.render(codec.parse(_raw(), config), {_KEY: bad}, config)


def test_pinned_header_and_single_macro_position(config):
    codec = ChronoInterfaceRoles()
    for changed in (_raw()[2:], _raw().replace('anchor'.encode('utf-16-le'), 'other'.encode('utf-16-le')),
                    _raw().replace('|'.encode('utf-16-le'), b'')):
        with pytest.raises(FormatError):
            codec.parse(changed, config)
    for changed in (_raw(command=_CALL.replace('true', 'false')), _raw(pad=1), _raw(command=_CALL + ' 2="x"')):
        assert codec.parse(changed, config).units[0].speaker is None
    with pytest.raises(FormatError):
        ChronoInterface().parse(_raw(), config)
    for opt in (dict(config, body='none'), dict(config, encoding='utf-8'), dict(config, body='adjacent')):
        with pytest.raises(FormatError):
            codec.validate_config(opt)


def test_single_branch_with_legacy_plan_compatibility():
    def rule(path, enabled):
        binding = stock.chrono_display(path, chapters=enabled)
        return GameAssetRule(path, binding.kind, CodecRef(binding.codec_id, '1.0.0', binding.config))

    old = [rule(path, False) for path in sorted(stock.CHRONO_NEW)]
    new = [rule(path, True) for path in sorted(stock.CHRONO_NEW | set(stock.CHRONO_PAGES))]
    source = GameSource('Data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0'), tuple(new), stock._CHRONO['Data.xp3'][2])
    ids = {r.codec.codec_id for r in new}
    for rows in (old, new):
        assert kiri_locales.stock_language([replace(source, rules=tuple(rows))], ids) == 'en'
    with pytest.raises(GameAssetError, match='Duplicate'):
        replace(source, rules=tuple(new + new[:1]))
    for broken in (new[:-1], [rule(_PATH, False) if r.pattern == _PATH else r for r in new],
                   [replace(new[0], pattern='*.ks'), *new[1:]], [replace(new[0], excludes=('x',)), *new[1:]]):
        with pytest.raises(GameAssetError, match='caption'):
            kiri_locales.stock_language([replace(source, rules=tuple(broken))], ids)
