# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from types import SimpleNamespace

import pytest
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import nora, psb_plain
from plugins.vn_kirikiri import nora_speakers as labels
from scriptneko.sdk import FormatError, GameAssetError
from test_marco_plain import _psb
from test_nora_plain import _scenario


def _sample():
    tree = _scenario()
    row = tree['scenes'][0]['texts'][0]
    row[1] = '先生'
    row[2][0][0] = '先生'
    row[2][2][0] = row[2][3][0] = row[0]
    return tree


@pytest.mark.parametrize('language', ['ja', 'en', 'zh-CN', 'zh-TW'])
def test_only_explicit_localized_display_name_is_rewritten(language):
    raw = _psb(_sample())
    doc = labels.review(raw, language)
    assert len(doc.units) == 1
    assert labels.rewrite(doc, {}) == raw
    assert labels.rewrite(doc, {doc.units[0].key: doc.units[0].source}) == raw
    replacement = 'Aliás'
    out = labels.rewrite(doc, {doc.units[0].key: replacement})
    labels.verify_edit(raw, out)
    assert out != raw
    a = psb_plain.parse(raw).root['scenes'][0]['texts'][0]
    b = psb_plain.parse(out).root['scenes'][0]['texts'][0]
    assert b[0] == a[0] == b[3][0]['name']
    assert b[0].index == a[0].index == b[3][0]['name'].index
    assert (b[1] == replacement) == (language == 'ja')
    if language == 'ja':
        assert b[1].index == b[2][0][0].index
    for i, lang in enumerate(nora._LOCALES):
        if lang == language:
            assert b[2][i][0] == replacement
            assert b[2][i][1:] == a[2][i][1:]
            assert nora.parse(out, nora.config(lang)).units[0].speaker == replacement
        else:
            assert b[2][i] == a[2][i]
            assert nora.parse(raw, nora.config(lang)).units == nora.parse(out, nora.config(lang)).units


@pytest.mark.parametrize('fault', ['missing', 'actor', 'disagreement', 'multivoice', 'wrongvoice', 'none'])
def test_no_implicit_or_disputed_japanese_alias(fault):
    tree = _sample()
    row = tree['scenes'][0]['texts'][0]
    if fault == 'missing':
        row[2][0][0] = None
    elif fault == 'actor':
        row[1] = row[2][0][0] = row[0]
    elif fault == 'disagreement':
        row[1] = '別名'
    elif fault == 'multivoice':
        row[3] *= 2
    elif fault == 'wrongvoice':
        row[3][0]['name'] = '別名'
    elif fault == 'none':
        row[0] = None
    with pytest.raises(FormatError):
        labels.review(_psb(tree), 'ja')


@pytest.mark.parametrize('value', [None, 42, '', '???', '[title]', 'A\0B', '\u202ex', 'x' * 161, ' x', '空'])
def test_unsupported_label_rejected(value):
    doc = labels.review(_psb(_sample()), 'ja')
    with pytest.raises(FormatError):
        labels.rewrite(doc, {doc.units[0].key: value})


@pytest.mark.parametrize('path', [
    ('scenes', 0, 'texts', 0, 0), ('scenes', 0, 'texts', 0, 1),
    ('scenes', 0, 'texts', 0, 3, 0, 'voice'), ('scenes', 0, 'texts', 0, 2, 1, 1),
    ('scenes', 0, 'texts', 0, 2, 2, 0), ('scenes', 0, 'texts', 1, 2, 1, 0),
    ('scenes', 0, 'lines', 0, 0), ('hash',),
])
def test_replay_rejects_mixed_or_unrelated_changes(path):
    raw = _psb(_sample())
    doc = labels.review(raw, 'en')
    out = labels.rewrite(doc, {doc.units[0].key: 'Aliás'})
    forged = psb_plain.rewrite_paths(out, {path: 'Different'})
    with pytest.raises(FormatError):
        labels.verify_edit(raw, forged)


def test_separate_manual_route_and_snapshot():
    raw = _psb(_sample())
    doc = labels.review(raw, 'en')
    with pytest.raises(FormatError):
        labels.rewrite(replace(doc, units=()), {})
    with pytest.raises(FormatError):
        labels.rewrite(doc, {'unknown': 'Choice'})
    with pytest.raises(FormatError):
        labels.rewrite(doc, {labels.review(raw, 'zh-CN').units[0].key: 'Alias'})
    out = labels.rewrite(doc, {doc.units[0].key: 'Aliás'})
    slot = loc._NORA_SPEAKERS
    assert slot not in loc.SLOTS
    assert loc.projected('a.scn', slot)
    assert not any(loc.projected('x.' + ext, slot) for ext in ('png', 'pimg', 'cur', 'ks', 'tlg'))
    rec = SimpleNamespace(name='a.scn')
    codec = SimpleNamespace(_decoded_blocks=lambda *args: (raw,))
    loc.verify_edit(codec, None, None, rec, out, slot)
    for wrong in (loc._NORA_UI, loc._NORA_DATA, replace(slot, digest='f' * 64)):
        with pytest.raises(GameAssetError):
            loc.verify_edit(codec, None, None, rec, out, wrong)
    cfg = nora.config('en')
    story = nora.parse(raw, cfg)
    dialogue = nora.render(story, {story.units[0].key: 'Different'}, cfg)
    with pytest.raises(GameAssetError):
        loc.verify_edit(codec, None, None, rec, dialogue, slot)
