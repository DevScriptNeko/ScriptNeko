# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic Midsummer Haze scenarios, prompts and plan compatibility."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_haze as haze, kag_labels as labels, kag_unicode as kag, kag_wrap as wrap
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag


def _digest(text):
    return sha256(text.encode()).hexdigest()


@pytest.mark.parametrize('trial', ['Changed', 'Próba'])
def test_restoring_exact_source_restores_paired_wraps(monkeypatch, trial):
    raw, cfg = _sample(monkeypatch, 'en')
    split = wrap._wrap('Fi') + wrap._wrap('rst')
    raw = raw.replace(wrap._wrap('First').encode(), split.encode())
    doc = kag.parse(raw, cfg)
    key = doc.units[0].key
    monkeypatch.setattr(haze, '_ORIGINAL_WORDS', {key: (_digest('First'), (2, 3))})
    assert kag.render(doc, {key: 'First'}, cfg) == raw
    edited = kag.render(doc, {key: trial}, cfg)
    current = kag.parse(edited, cfg)
    assert current.units[0].source == trial
    expected = raw if trial == 'Changed' else BOM_UTF16_LE + raw.decode('cp932').encode('utf-16-le')
    assert kag.render(current, {key: 'First'}, cfg) == expected
    ordinary = kag.render(current, {key: 'Third'}, cfg)
    assert wrap._wrap('Third') in ordinary.decode('utf-16' if ordinary.startswith(BOM_UTF16_LE) else 'cp932')
    with pytest.raises(FormatError):
        kag.render(current, {key: '[jump]'}, cfg)


def _config(dialect):
    return {'variant': kag.VARIANT, 'dialect': dialect}


def _sample(monkeypatch, lang):
    eng = lang == 'en'
    cmd = '@wait time=12'
    who = wrap._wrap('Alice') + '[r]' if eng else '【Alice】[r]'
    shape = '@layerkesu\r\n{}\r\n{}\r\n' + cmd + '\r\n{}[p]\r\n[cm]\r\n{}[p]\r\n'
    token = wrap._wrap if eng else str
    story = shape.format(who, token('First'), token('Last'), token('Narration'))
    mask = shape.format(who, '\0', '\0', '\0')
    key = f'haze-{lang}-quoted'
    if eng:
        monkeypatch.setattr(wrap, '_HAZE', _digest(shape.format('\0[r]', '\0', '\0', '\0')))
        monkeypatch.setattr(wrap, '_HAZE_LABELS', _digest(who))
    else:
        for bom, enc, attr in ((b'', 'cp932', '_LAYOUT_SHA256'),
                               (BOM_UTF16_LE, 'utf-16-le', '_UTF16_LAYOUT_SHA256')):
            doc = KagScenario().parse(bom + story.encode(enc), {'variant': 'kag-text-v1', 'encoding': enc})
            monkeypatch.setattr(labels, attr, labels._structure(doc)[0])
    monkeypatch.setitem(haze._MARKS, key, _digest(mask))
    monkeypatch.setitem(haze._QUOTES, key, ((2, 5, 2),))
    return story.encode('cp932'), _config(key)


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_preserve_old_keys_and_pinned_quotation_after_edit(monkeypatch, lang):
    raw, cfg = _sample(monkeypatch, lang)
    legacy = kag.parse(raw, _config('labels' if lang == 'ja' else 'wrap'))
    assert [u.speaker for u in legacy.units] == ['Alice', None, None]
    doc = kag.parse(raw, cfg)
    assert [u.key for u in doc.units] == [u.key for u in legacy.units]
    assert [u.speaker for u in doc.units] == ['Alice', 'Alice', None]
    assert kag.render(doc, {}, cfg) == raw
    edits = {u.key: 'Cześć ' + str(u.order) for u in doc.units}
    result = kag.render(doc, edits, cfg)
    assert result.startswith(BOM_UTF16_LE)
    fresh = kag.parse(result, {**cfg, 'variant': kag.LOCAL})
    assert fresh.units == tuple(replace(u, source=edits[u.key]) for u in doc.units)
    for invalid in (raw.replace(b'Alice', b'Jane'), raw.replace(b'@wait time=12', b'@jump target=*end')):
        with pytest.raises(FormatError):
            kag.parse(invalid, cfg)


@pytest.fixture
def prompt(monkeypatch):
    cfg = _config('ui-haze-en-prompts')
    key = cfg['dialect']
    shape = 'prompt += "{} \'" + pageName + "\' {}";\r\nnote = "{}"\r\n"{}";\r\n'
    monkeypatch.setitem(haze._SHAPE, key, _digest(shape.format(*['\0'] * 4)))
    monkeypatch.setitem(haze._SLOTS, key, (*haze._SLOTS[key][5:7], (2, haze._SAVE)))
    monkeypatch.setitem(haze._SLOTS, key, tuple((1 if i == 1811 else i, slots)
                                                for i, slots in haze._SLOTS[key]))
    return shape.format('Write', 'now', 'a' * 25, 'b').encode(), cfg


def test_second_literal_and_split_error_roundtrip(prompt):
    raw, cfg = prompt
    doc = kag.parse(raw, cfg)
    assert [(u.key, u.source) for u in doc.units] == [
        ('ui-1', 'Write'), ('ui-1-1', 'now'), ('ui-2', 'a' * 25 + 'b')]
    assert kag.render(doc, {}, cfg) == raw
    edited = kag.render(doc, {'ui-1-1': 'later', 'ui-2': 'Short'}, cfg)
    assert edited == raw.replace(b'now', b'later').replace(b'a' * 25, b'Short').replace(b'"b"', b'""')
    again = kag.parse(edited, cfg)
    assert kag.render(again, {u.key: u.source for u in doc.units}, cfg) == raw
    for tampered in (edited.replace(b'pageName', b'other'), edited.replace(b'"\x27 ', b'" '),
                     edited.replace(b'Short"\r\n""', b'S"\r\n"hort"')):
        with pytest.raises(FormatError):
            kag.parse(tampered, cfg)


@pytest.mark.parametrize('bad', [' x', 'x ', 'x\ny', 'x"y', 'x\\y', 'x;y', 'x[y]', '%x', 'a' * 129])
def test_command_edits_rejected(prompt, bad):
    raw, cfg = prompt
    for key in ('ui-1', 'ui-1-1', 'ui-2'):
        with pytest.raises(FormatError):
            kag.render(kag.parse(raw, cfg), {key: bad}, cfg)


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_legacy_and_full_rules_exclusive_to_their_edition(lang):
    edition, = [e for e in kiri_kag._ARCHIVES if e.pair == 'haze' and e.locale == lang]

    def rule(name, dialect):
        return GameAssetRule(name, 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', _config(dialect)))

    name = kiri_kag._HAZE_STORY[lang]
    legacy = rule(name, 'labels' if lang == 'ja' else 'wrap')
    story = rule(name, f'haze-{lang}-quoted')
    previous = tuple(rule(p, d) for p, (d, _) in kiri_kag.menu_fields(edition).items())
    updated = tuple(rule(p, d) for p, (d, _) in kiri_kag._fields(edition).items())
    assert kiri_kag._io_rules(edition, (*previous, legacy))
    assert kiri_kag._io_rules(edition, (*updated, story))
    assert not kiri_kag._io_rules(edition, (*previous, story))
    assert not kiri_kag._io_rules(edition, (*updated, legacy))
    assert not kiri_kag._io_rules(edition, (*updated, replace(story, pattern='*.ks')))
    assert kiri_kag.binding(edition, name, b'wrong') is None
    assert all(not kiri_kag._io_rules(e, (*updated, story)) for e in kiri_kag._ARCHIVES if e != edition)
