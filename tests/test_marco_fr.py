# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic tests for manually adding a missing French branch to an inspected SCN."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256

import pytest
from plugins.vn_kirikiri import marco, marco_fr, psb_plain
from scriptneko.sdk import FormatError
from test_marco_plain import _psb, _scenario


def _scene():
    game = _scenario()
    rows = game['scenes'][0]['texts']
    rows[1][3] = rows[1][3][:1]
    unnamed = deepcopy(rows[2])
    unnamed[2].append([None, 'Nuage', ''])
    rows.extend([deepcopy(rows[0]), unnamed, deepcopy(unnamed)])
    rows[3][2][4][1] = 'Bonjour'
    rows[5][2][4][1] = 'Autre'
    return game


def _stock(monkeypatch, game=None):
    raw = _psb(_scene() if game is None else game)
    monkeypatch.setattr(marco_fr, '_STOCK', {sha256(raw).hexdigest(): ((0, 1), (0, 2))})
    return raw


@pytest.mark.parametrize('language,names,sources', [
    ('ja', ['空', None], ['空だ', '雲']),
    ('en', ['Sky', None], ['Go', 'Cloud']),
])
def test_review_does_not_expose_any_unconfirmed_french(monkeypatch, language, names, sources):
    raw = _stock(monkeypatch)
    doc = marco_fr.review(raw, language)
    assert doc.state.source == language
    assert doc.state.target == 'fr'
    assert [u.source for u in doc.units] == sources
    assert [u.speaker for u in doc.units] == names
    assert doc.state.witnesses == (('Ciel', 2), (None, 2))
    assert marco_fr.supplement(doc, {}) == raw
    with pytest.raises(FormatError):
        marco.render(doc, {}, marco.config(language))


@pytest.mark.parametrize('indices', [(0,), (1,), (0, 1)])
def test_only_confirmed_missing_cells_are_added(monkeypatch, indices):
    raw = _stock(monkeypatch)
    doc = marco_fr.review(raw, 'en')
    edits = {doc.units[i].key: ('Salut !' if i == 0 else 'Cloud') for i in indices}
    out = marco_fr.supplement(doc, edits)
    assert out != raw
    old, new = psb_plain.parse(raw), psb_plain.parse(out)
    assert new.strings == (*old.strings, *edits.values())
    rows = new.root['scenes'][0]['texts']
    for i in indices:
        assert rows[i + 1][2].pop() == (['Ciel', 'Salut !', ''] if i == 0 else [None, 'Cloud', ''])
    psb_plain._check_tree(old.root, new.root, None)
    for lang in ('ja', 'en', 'zh-CN', 'zh-TW'):
        assert marco.parse(out, marco.config(lang)).units == marco.parse(raw, marco.config(lang)).units
    fr = marco.config('fr')
    updated = marco.parse(out, fr)
    assert len(updated.units) == len(marco.parse(raw, fr).units) + len(indices)
    assert marco.render(updated, {}, fr) == out
    assert marco_fr.replay(raw, out)
    assert not marco_fr.replay(raw, raw)
    assert not marco_fr.replay(out, raw)
    changed = psb_plain.rewrite_paths(out, {('hash',): 'different'})
    assert not marco_fr.replay(raw, changed)
    wrong_name = psb_plain.rewrite_paths(out, {('scenes', 0, 'texts', 0, 2, 4, 0): 'Alias'})
    assert not marco_fr.replay(raw, wrong_name)
    missing = _scene()
    missing['scenes'][0]['texts'] = []
    assert not marco_fr.replay(raw, _psb(missing))
    with pytest.raises(FormatError):
        marco_fr.review(out, 'en')


@pytest.mark.parametrize('value', [None, 2, '', '  ', 'a\nb', '[tag]', 'x%y', '\ud800', 'z' * 16385])
def test_unsupported_approvals_fail(monkeypatch, value):
    doc = marco_fr.review(_stock(monkeypatch), 'en')
    with pytest.raises(FormatError):
        marco_fr.supplement(doc, {doc.units[0].key: value})


def test_reject_stale_source_or_wrong_keys(monkeypatch):
    raw = _stock(monkeypatch)
    en = marco_fr.review(raw, 'en')
    ja = marco_fr.review(raw, 'ja')
    for bad in (raw[:-1], raw + b'!', _psb(_scenario())):
        with pytest.raises(FormatError):
            marco_fr.review(bad, 'en')
    for lang in ('fr', 'zh-TW', None):
        with pytest.raises(FormatError):
            marco_fr.review(raw, lang)
    for approvals in ({ja.units[0].key: 'Bonjour'}, {'fr-scene-0-texts-1': 'Bonjour'}, None):
        with pytest.raises(FormatError):
            marco_fr.supplement(en, approvals)
    for altered in (replace(en, units=ja.units), replace(en, state=ja.state),
                    replace(en, state=replace(en.state, witnesses=())), replace(en, raw=raw + b'!')):
        with pytest.raises(FormatError):
            marco_fr.supplement(altered, {})


@pytest.mark.parametrize('fault', [
    'wrong-actor', 'chorus', 'wrong-name', 'null-to-empty', 'aux', 'no-second-witness',
    'wrong-parent-name', 'unexpected-gap', 'unnamed-voice', 'source-control',
])
def test_unknown_relations_rejected_even_when_input_is_pinned(monkeypatch, fault):
    game = _scene()
    rows = game['scenes'][0]['texts']
    if fault == 'wrong-actor':
        rows[1][3][0]['name'] = 'another'
    elif fault == 'chorus':
        rows[1][3] *= 2
    elif fault == 'wrong-name':
        rows[3][2][4][0] = 'Autre'
    elif fault == 'null-to-empty':
        rows[4][2][4][0] = ''
    elif fault == 'aux':
        rows[0][2][4][2] = 'code'
    elif fault == 'no-second-witness':
        rows.pop()
    elif fault == 'wrong-parent-name':
        rows[1][1] = 'Autre'
    elif fault == 'unexpected-gap':
        rows[4][2].pop()
    elif fault == 'unnamed-voice':
        rows[2][3] = rows[0][3]
    elif fault == 'source-control':
        rows[1][2][1][1] = '[tag]'
    with pytest.raises(FormatError):
        marco_fr.review(_stock(monkeypatch, game), 'en')


def test_corrupt_fresh_fields_rejected(monkeypatch):
    raw = _stock(monkeypatch)
    doc = marco_fr.review(raw, 'ja')
    old_cell = marco_fr._cell

    def broken_name(donor, slot):
        return old_cell([None, *donor[1:]], slot)

    monkeypatch.setattr(marco_fr, '_cell', broken_name)
    with pytest.raises(FormatError):
        marco_fr.supplement(doc, {doc.units[0].key: 'Salut'})
