# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic Ponscripter chapters. No game installations or profiles required."""
from dataclasses import replace

import pytest

from plugins.vn_ponscripter.narcissu_scenario import PlainPonscripterLiterals
from scriptneko.game_assets.contracts import GameAssetError, configuration, profile_from_dict, profile_to_dict
from scriptneko.vn_auto.scan import scan, validate_plan
from test_vn_auto_ons import _archive
from test_vn_auto_scan import providers


def _chapter(branch, tag, body):
    return f"""*{branch}_mini_title
{body}
if %unvoiced_mode == 0 goto *generated_demo_voiced_{tag}
goto *generated_demo_unvoiced_{tag}
*generated_demo_voiced_{tag}
goto *demo_continue_{tag}
*generated_demo_unvoiced_{tag}
goto *demo_continue_{tag}
*demo_continue_{tag}
goto *home
"""


_HEADER = '*define\ntextgosub *handler\nclickstr "",2\ngame\n*start\n^Shared note@\n'
_JA = _chapter('a', 'jp', '^ここです。@\n^いいえ。@\n*shadow\nh_centreline ^秘密@\n^秘密@\n'
               '*sound\n^~c7~dwave 1,"clip.ogg"\n*scene\n^はい。@')
_EN = _chapter('b', 'other', 'lsp 1,":a;english\\sys\\choice.png",0,0\n^The question@\n^Are you sure?@')
_TEXT = _HEADER + _JA + _EN + '*home\n^Shared ending@\n*handler\nreturn\n'


@pytest.mark.parametrize(('locale', 'expected'), [('ja', ['ここです。', 'いいえ。', 'はい。']),
                                                 ('en', ['The question', 'Are you sure?'])])
def test_plain_track_roundtrip_locale_and_scope(tmp_path, locale, expected):
    raw = _TEXT.replace('\n', '\r\n').encode('utf-8-sig')
    (tmp_path / '0.utf').write_bytes(raw)
    (tmp_path / 'arc.nsa').write_bytes(_archive())
    result = scan(tmp_path, providers, source_locale=locale, target_locale='pl')
    assert result.languages == {'en', 'ja'} and result.profile.source_locales == (locale,)
    assert (result.lines, result.images, result.speaker_lines) == (len(expected), 1, 0)
    assert result.issues['unsupported'] == (2 if locale == 'ja' else 0)
    assert all(p['original_sha256'] == p['noop_sha256'] != p['edited_sha256'] for p in result.evidence)
    sealed = profile_from_dict(profile_to_dict(result.profile))
    assert validate_plan(sealed) == ('vn_ponscripter',)
    with pytest.raises(GameAssetError):
        validate_plan(replace(sealed, source_locales=('fr',)))
    rule, = [r for s in sealed.sources for r in s.rules if r.kind == 'dialogue']
    config = configuration(rule.codec.config)
    codec = PlainPonscripterLiterals()
    document = codec.parse(raw, config)
    assert [u.source for u in document.units] == expected
    assert codec.render(document, {}, config) == raw
    edits = {u.key: f'Próba {i}' for i, u in enumerate(document.units)}
    changed = codec.render(document, edits, config)
    wanted = raw
    for i, value in enumerate(expected):
        wanted = wanted.replace(value.encode(), f'Próba {i}'.encode())
    assert changed == wanted
    fresh = PlainPonscripterLiterals().parse(changed, config)
    assert {u.key: u.source for u in fresh.units} == edits
    assert codec.render(fresh, {u.key: u.source for u in document.units}, config) == raw
    assert (tmp_path / '0.utf').read_bytes() == raw


@pytest.mark.parametrize('locale', [None, 'de'])
def test_parallel_tracks_require_an_explicit_supported_source(tmp_path, locale):
    (tmp_path / '0.utf').write_bytes(_TEXT.encode())
    result = scan(tmp_path, providers, source_locale=locale, target_locale='en')
    assert not result.profile and not result.lines and not result.evidence
    assert result.languages == {'en', 'ja'}
    assert result.issues['language_variant' if locale else 'source_language']


@pytest.mark.parametrize(('original', 'changed'), [
    ('*a_mini_title', '*a_other'), ('*b_mini_title', '*b_other'),
    ('if %unvoiced_mode == 0', ';if %unvoiced_mode == 0'),
    ('*generated_demo_voiced_jp\ngoto *demo', '*fake\ngoto *demo'),
    ('goto *demo_continue_jp', 'goto *other_continue_jp'),
    ('*scene', '*shadow'), ('*scene', '*SHADOW'), ('*scene', '*bad name'),
    ('*scene', '*other_continue_jp'), ('*scene', '*generated_other_unvoiced_jp'),
    ('english\\sys', 'other\\sys'), ('^The question', '^はい'), ('^The question', '^Do'),
    ('^いいえ。@\n*shadow', '^No\n*shadow'), ('^ここです。@', '^No'),
    ('demo_voiced_other', 'other_voiced_other'), ('*b_mini_title', '*b_mini_title\n*bad_mini_title'),
])
def test_incomplete_or_conflicting_tracks_never_revert_to_a_mixed_script(tmp_path, original, changed):
    text = _TEXT.replace(original, changed)
    assert text != _TEXT
    (tmp_path / '0.utf').write_bytes(text.encode())
    result = scan(tmp_path, providers, source_locale='ja', target_locale='en')
    assert not result.profile and not result.lines and not result.evidence
    assert result.issues['ambiguous']


def test_single_track_source_and_legacy_rules_unchanged(tmp_path):
    (tmp_path / '0.utf').write_bytes((_HEADER + ';*generated_demo_voiced_jp\n^おはよう。\n').encode())
    result = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert result.profile and result.lines == 2 and not result.profile.source_locales
    assert validate_plan(result.profile) == ('vn_ponscripter',)
    assert configuration(result.profile.sources[0].rules[0].codec.config)['sections'] == [
        {'start_label': 'start', 'end_label': None}
    ]
