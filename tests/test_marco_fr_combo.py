# SPDX-License-Identifier: GPL-3.0-only
"""Joint French additions and corrections. Deliberately keep authorization paths separate."""
import pytest
from plugins.vn_kirikiri import marco, marco_fr, psb_plain
from scriptneko.sdk import FormatError
from test_marco_fr import _stock


@pytest.mark.parametrize('language', ['ja', 'en'])
@pytest.mark.parametrize('approved', [(0,), (1,), (0, 1)])
def test_combine_with_shared_pool_and_explicit_replay(monkeypatch, language, approved):
    raw = _stock(monkeypatch)
    review = marco_fr.review(raw, language)
    approvals = {review.units[i].key: 'Bonjour' for i in approved}
    fr = marco.config('fr')
    original = marco.parse(raw, fr)
    # Row 0 and the choice initially share the same pool slot. Editing them
    # differently must retain all original names, choices and commands.
    revisions = {original.units[0].key: 'Bonjour', original.units[-1].key: 'Un choix'}
    combined = marco_fr.combine(review, approvals, revisions)
    assert marco_fr.replay(raw, combined)
    assert combined == marco_fr.combine(review, approvals, dict(reversed(tuple(revisions.items()))))
    fresh = marco.parse(combined, fr)
    expected = {u.key: (revisions.get(u.key, u.source), u.speaker) for u in original.units}
    expected.update({f'fr-scene-0-texts-{i + 1}': ('Bonjour', 'Ciel' if i == 0 else None)
                     for i in approved})
    assert {u.key: (u.source, u.speaker) for u in fresh.units} == expected
    for other in ('ja', 'en', 'zh-CN', 'zh-TW'):
        cfg = marco.config(other)
        assert marco.parse(raw, cfg).units == marco.parse(combined, cfg).units


def test_combine_without_approvals_is_ordinary_export(monkeypatch):
    raw = _stock(monkeypatch)
    doc = marco_fr.review(raw, 'ja')
    settings = marco.config('fr')
    existing = marco.parse(raw, settings)
    edits = {existing.units[0].key: 'Autre'}
    out = marco_fr.combine(doc, {}, edits)
    assert out == marco.render(existing, edits, settings)
    assert not marco_fr.replay(raw, out)
    assert marco_fr.combine(doc, {}, {}) == raw


@pytest.mark.parametrize('wrong', [
    {'fr-scene-0-texts-1': 'g'}, {'ja-scene-0-texts-0': 'g'},
    {'fr-scene-0-texts-0': '[x]'}, {'fr-scene-0-texts-0': ''}, None,
])
def test_unapproved_or_unsafe_edits_fail(monkeypatch, wrong):
    raw = _stock(monkeypatch)
    review = marco_fr.review(raw, 'en')
    with pytest.raises(FormatError):
        marco_fr.combine(review, {review.units[0].key: 'Un'}, wrong)


@pytest.mark.parametrize('path', [
    ('scenes', 0, 'texts', 0, 2, 1, 1),
    ('scenes', 0, 'texts', 1, 2, 4, 0),
    ('scenes', 0, 'texts', 1, 2, 4, 2),
    ('scenes', 0, 'texts', 1, 3, 0, 'voice'),
    ('scenes', 0, 'lines', 0, 0),
    ('hash',),
])
def test_replay_does_not_authorize_unrelated_changes(monkeypatch, path):
    raw = _stock(monkeypatch)
    review = marco_fr.review(raw, 'ja')
    out = marco_fr.combine(review, {review.units[0].key: 'Un'}, {'fr-scene-0-texts-0': 'Deux'})
    forged = psb_plain.rewrite_paths(out, {path: 'Different'})
    try:
        recognized = marco_fr.replay(raw, forged)
    except FormatError:
        recognized = False
    assert not recognized
