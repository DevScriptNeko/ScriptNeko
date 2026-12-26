# SPDX-License-Identifier: GPL-3.0-only
"""Controlled tests of Seven Days message-only replay, without any game data."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import seven_days_messages as messages, seven_days_revision as revision
from plugins.vn_kirikiri.scenario import KagScenario
from plugins.vn_kirikiri.seven_days_config_ui import encoding
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock, kiri_seven_revision


@pytest.fixture
def sample(monkeypatch):
    def make(dialect):
        lines = ['// fixture\r\n'] * 2058
        if dialect == 'ja-save-errors':
            for n in (1944, 1972):
                lines[n - 1] = 'notify("' + 'Z' * 25 + '"\r\n'
                lines[n] = ' "more");\r\n'
            lines[2035] = 'notify("Mismatch", "Error");\r\n'
            lines[2055:2058] = ['notify("' + 'a' * 12 + '"\r\n', '"' + 'b' * 20 + '"\r\n',
                                ' "Info(" + e.message + ")", "Failure");\r\n']
        elif dialect == 'en-launch':
            lines[177] = 'notify(app.title + " failed");\r\n'
        elif dialect == 'ja-audio':
            lines[767] = 'notify("buffer");\r\n'
            lines[897] = 'notify("Check totalNumSEBuf first");\r\n'
        elif dialect == 'ja-copy':
            lines[788] = 'notify("' + 'Z' * 25 + '"\r\n'
            lines[789] = ' "more");\r\n'
        raw = encoding(lines)
        from re import sub
        masked = sub('"([^"]*)"', '"\0"', ''.join(lines))
        if dialect == 'en-launch':
            masked = masked.replace('"\0"', '" \0"')
        if dialect == 'ja-save-errors':
            masked = masked.replace('"\0" + e.message + "\0"', '"\0(" + e.message + ")"')
        monkeypatch.setitem(messages._SHAPE, dialect, sha256(encoding([masked])).hexdigest())
        return raw, dict(variant=kiri_stock._SEVEN_DISPLAY, dialect=dialect)
    return make


@pytest.mark.parametrize('dialect,count', [('en-launch', 1), ('ja-copy', 1), ('ja-audio', 2), ('ja-save-errors', 6)])
def test_system_alerts_replay_and_undo(sample, dialect, count):
    raw, config = sample(dialect)
    codec = KagScenario()
    base = codec.parse(raw, config)
    assert len(base.units) == count and all(not u.speaker for u in base.units)
    assert codec.render(base, {}, config) == raw
    for target in ('T', 'T' * 256, 'T' * 24 + '\U0001f430' + 'new'):
        edits = {u.key: ('x totalNumSEBuf' if 'totalNumSEBuf' in u.source else target) for u in base.units}
        changed = codec.render(base, edits, config)
        assert changed != raw
        fresh = codec.parse(changed, config)
        assert {u.key: u.source for u in fresh.units} == edits
        revision._verify_text(codec, config, raw, changed)
        assert codec.render(fresh, {u.key: u.source for u in base.units}, config) == raw
        if dialect == 'ja-save-errors':
            assert '" + e.message + ")", "' in changed.decode('utf-16')
        if dialect == 'en-launch':
            assert 'app.title + " ' in changed.decode('utf-16')


@pytest.mark.parametrize('value', ['', ' spaces', 'co\\de', 'bad" + e', 'X\nY', 'word\x00', 'T' * 257, '@token'])
def test_alerts_reject_control_edits(sample, value):
    raw, config = sample('ja-copy')
    codec = KagScenario()
    doc = codec.parse(raw, config)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: value}, config)


def test_alerts_require_exact_template_and_dynamic_argument(sample):
    raw, config = sample('ja-save-errors')
    codec = KagScenario()
    for other in (raw[2:], raw[:-2], raw.replace('e.message'.encode('utf-16-le'), 'm.message'.encode('utf-16-le')),
                  raw.replace('Z"\r\n "m'.encode('utf-16-le'), '"\r\n "Zm'.encode('utf-16-le'))):
        with pytest.raises(FormatError):
            codec.parse(other, config)
    doc = codec.parse(raw, config)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=()), {}, config)
    with pytest.raises(FormatError):
        codec.render(doc, {'bad-key': 'text'}, config)
    audio, config = sample('ja-audio')
    speech = codec.parse(audio, config)
    for value in ('missing', 'totalNumSEBuf totalNumSEBuf'):
        with pytest.raises(FormatError):
            codec.render(speech, {speech.units[1].key: value}, config)


@pytest.mark.parametrize('ordinal,language', tuple(messages.ROUTES))
def test_exact_alert_role_and_revision_boundary(sample, ordinal, language):
    dialect = messages.ROUTES[ordinal, language]
    raw, config = sample(dialect)
    _, selected = revision._text(ordinal, language)
    assert selected == config
    other = 'en' if language == 'ja' else 'ja'
    with pytest.raises(GameAssetError):
        revision._text(ordinal, other)
    stock = 'seven-' + language
    path = next(p for p, (_, roles) in kiri_stock._SEVEN_MESSAGES.items() if roles.get(stock) == dialect)
    assert kiri_stock.candidate(stock, 'data.xp3', path)
    assert not kiri_stock.candidate('seven-' + other, 'data.xp3', path)
    assert kiri_stock.binding(stock, 'data.xp3', path, raw, include_saves=True) is None
    assert kiri_seven_revision.ui('seven-days-local-' + language + '-v1', path).config == config
    assert kiri_seven_revision.ui('seven-days-local-' + other + '-v1', path) is None
