# SPDX-License-Identifier: GPL-3.0-only
"""Combined text and image edits on a disposable, synthetic localized pair."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana, morgana_hint as hint
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales
from scriptneko.vn_auto.scan import scan, validate_plan
from test_morgana_plain import CFG, _marker, _raw
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import native
from test_vn_auto_xp3_plain import NEW_PNG, PNG


_BODY = 'Example\r\n;closeButtonHint = "Close";\r\nTrailer\r\n'
_STORY = '[2actor]\r\nHello[p][cm]\r\n'


@pytest.fixture
def template(monkeypatch):
    digest = sha256(_BODY.replace('Close', '\0').encode()).hexdigest()
    monkeypatch.setattr(hint, '_TEMPLATES', frozenset([digest]))
    return _raw(_BODY)


@pytest.fixture
def pair(monkeypatch, tmp_path, template):
    base, common, notice = native('base', [('shared.png', PNG)])
    slot, raw, same = native('en', [('scenario/macro.ks', _raw(_marker())),
                                    ('scenario/test.ks', _raw(_STORY)), (hint.PATH, template),
                                    ('title.png', PNG), ('system/hidden.tjs', b'opaque')])
    assert notice == same
    base, slot = (replace(s, title='morgana') for s in (base, slot))
    ui = replace(slot, locale='en-ui', stories=slot.stories + 1)
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'SLOTS', (base, slot))
    monkeypatch.setattr(loc, '_MORGANA_UI', (ui,))
    monkeypatch.setattr(loc, 'VARIANTS', {s.variant: s for s in (base, slot, ui)})
    monkeypatch.setitem(kiri_locales._MORGANA_UI, 'morgana',
                        {s.locale: (s.path, s.digest) for s in (base, slot)})
    (tmp_path / slot.path).write_bytes(raw)
    (tmp_path / base.path).write_bytes(common)
    return raw, {'variant': slot.variant}, {'variant': ui.variant}


def test_pinned_history_slots_preserve_existing_variants():
    assert len(loc._MORGANA_UI) == 13
    for ext in loc._MORGANA_UI:
        original, = [s for s in loc.SLOTS if s.title == ext.title and s.path == ext.path]
        assert original.variant != ext.variant and original.stories + 1 == ext.stories
        assert kiri_locales._MORGANA_UI[ext.title][original.locale] == (ext.path, ext.digest)
        assert not loc.projected(hint.PATH, original)
        assert loc.projected(hint.PATH, ext)
        assert not loc.projected('system/override.tjs', ext)


def test_select_history_and_dialogue_in_one_plan(pair, tmp_path):
    result = scan(tmp_path, providers, target_locale='pl', source_locale='en')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert (result.lines, result.speaker_lines, result.images) == (2, 1, 2)
    assert result.profile.source_locales == ('en',)
    sources = result.profile.sources
    story, = [s for s in sources if s.name == 'data_en.xp3']
    assert story.archive.config['variant'] == pair[2]['variant']
    assert [r.pattern for r in story.rules if r.pattern.endswith('.tjs')] == [hint.PATH]
    for unsafe in (replace(story, sha256='0' * 64), replace(story, name='data_fr.xp3'),
                   replace(story, rules=tuple(r for r in story.rules if r.pattern != hint.PATH))):
        with pytest.raises(GameAssetError):
            kiri_locales.localized_language(tuple(unsafe if s == story else s for s in sources))
    assert not scan(tmp_path, providers, target_locale='pl').profile


def test_rebuild_history_dialogue_and_artwork(pair, template):
    raw, legacy, config = pair
    source, codec = BytesIO(raw), XP3ArchiveCodec()
    assert hint.PATH not in {m.name for m in codec.inspect(source, legacy).members}
    index = codec.inspect(source, config)
    by_name = {m.name: m.key for m in index.members}
    assert [n for n in by_name if n.endswith('.tjs')] == [hint.PATH]
    noop = BytesIO()
    codec.rebuild(source, index, {}, noop, config)
    assert noop.getvalue() == raw
    doc = morgana.parse(template, CFG)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [(hint.KEY, 'Close', None)]
    translated = morgana.render(doc, {hint.KEY: 'Zamknij historię'}, CFG)
    assert translated == _raw(_BODY.replace('Close', 'Zamknij historię'))
    edits = {hint.PATH: translated, 'scenario/test.ks': _raw(_STORY.replace('Hello', 'Cześć')),
             'title.png': NEW_PNG}
    output = BytesIO()
    codec.rebuild(source, index, {by_name[n]: BytesIO(v) for n, v in edits.items()}, output, config)
    reader = XP3ArchiveCodec()
    fresh = reader.inspect(output, config)
    for name, value in edits.items():
        dest = BytesIO()
        reader.read_member(output, fresh, by_name[name], dest, config)
        assert dest.getvalue() == value
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {by_name[hint.PATH]: BytesIO(translated + _raw('extra'))},
                      BytesIO(), config)
    assert source.getvalue() == raw


@pytest.mark.parametrize('bad', ['', ' ', ' A', 'A ', '"x"', '\\n', '\r', 'a\nb', 'test\0', 'a' * 97,
                                 'a\x24{v}', 'x&t', 'x[1]', 'a;b', 'x\u202e', 'x\tz'])
def test_reject_unsafe_or_dynamic_history_text(template, bad):
    doc = morgana.parse(template, CFG)
    with pytest.raises(FormatError):
        morgana.render(doc, {hint.KEY: bad}, CFG)
    assert not morgana.candidate(hint.PATH, _raw(_BODY.replace('Close', bad)))


def test_reject_other_templates_or_paths(template):
    assert morgana.candidate(hint.PATH, template)
    assert not morgana.candidate('system/other.tjs', template)
    for body in (_BODY * 2, _BODY.replace('Trailer', 'Other'), _BODY.replace('\r\n', '\n')):
        assert not morgana.candidate(hint.PATH, _raw(body))
