# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic speaker macro fixtures. No game files or interpreter required."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana, morgana_names as names
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales, kiri_reopen, kirikiri
from scriptneko.vn_auto.model import Binding
from scriptneko.vn_auto.scan import _plan, validate_plan
from test_morgana_plain import _marker, _raw
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import native


TEXT = ('; untouched\r\n' + _marker('one') + '\r\n' + _marker('two') +
        '\r\n[macro name=three][ctrlSpeakingPerson speaker="another"]'
        '[hisout txt="　- Nora  -"][endmacro]\n')
RAW = _raw(TEXT)
CONFIG = dict(encoding='utf-16-le', variant=morgana.VARIANT,
              speakers=('one', 'three', 'two'), dialect=names.DIALECT)


@pytest.fixture
def doc(monkeypatch):
    assert morgana.speaker_ids(RAW) == list(CONFIG['speakers'])
    pin = names._collect(RAW, CONFIG['speakers']).state.pin
    assert pin not in names._PINS
    with pytest.raises(FormatError):
        morgana.parse(RAW, CONFIG)
    monkeypatch.setattr(names, '_PINS', frozenset((pin,)))
    return morgana.parse(RAW, CONFIG)


def test_names_and_history_share_only_exact_labels(doc):
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('name-one', 'Mia', None), ('name-three', 'Nora', None)]
    assert morgana.render(doc, {}, CONFIG) == RAW
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, CONFIG) == RAW
    edits = {'name-one': 'Jo & Li', 'name-three': 'İpek'}
    data = morgana.render(doc, edits, CONFIG)
    assert data == _raw(TEXT.replace('Mia', 'Jo & Li').replace('Nora', 'İpek'))
    fresh = morgana.parse(data, CONFIG)
    assert fresh.units == tuple(replace(u, source=edits[u.key]) for u in doc.units)
    assert morgana.render(fresh, {u.key: u.source for u in doc.units}, CONFIG) == RAW
    with pytest.raises(FormatError):
        morgana.parse(data, dict(CONFIG, dialect=morgana.BOOKMARKS))


@pytest.mark.parametrize('bad', [
    '', ' name', 'name ', 'name\n', '[jump]', '&mp.name', '%role', 'a"', "x\\y", 'x' * 97,
    'Nora', 'name\x00', 'A\u202eB', 'X\ud800', 'a\tb', '1\x602', '???', '@cmd', 'x|y', None, False,
])
def test_no_active_value_or_merged_label(doc, bad):
    with pytest.raises(FormatError):
        morgana.render(doc, {'name-one': bad}, CONFIG)


def test_nfc_equivalents_never_merge(doc):
    with pytest.raises(FormatError):
        morgana.render(doc, {'name-one': 'Mía', 'name-three': 'Mi\u0301a'}, CONFIG)
    with pytest.raises(FormatError):
        morgana.parse(_raw(TEXT.replace('Mia', 'Mía').replace('Nora', 'Mi\u0301a')), CONFIG)


def test_history_limit_applies_to_the_label_without_its_frame(doc):
    value = 'Ł' * 96
    data = morgana.render(doc, {'name-three': value}, CONFIG)
    assert data == _raw(TEXT.replace('Nora', value))
    assert morgana.parse(data, CONFIG).units[-1].source == value
    with pytest.raises(FormatError):
        morgana.render(doc, {'name-three': value + 'x'}, CONFIG)


@pytest.fixture
def english_pair(monkeypatch):
    variant = 'plain-morgana-en-window-v1'
    base = 'plain-morgana-base-v1'
    slots = kiri_locales._MORGANA_WINDOW['morgana']
    kag = CodecRef('vn_kirikiri:kag', '1.0.0', dict(CONFIG, dialect=morgana.BOOKMARKS))
    rules = tuple(GameAssetRule(p, 'dialogue', kag) for p in
                  ('system/MainWindow.tjs', 'system/Override.tjs', 'scenario/story.ks'))
    labels = GameAssetRule(names.PATH, 'dialogue', replace(kag, config=CONFIG))
    art = GameAssetRule('*.png', 'image', CodecRef('vn_kirikiri:png', '1.0.0', {}))
    xp3 = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': variant})
    language = GameSource(slots['en'][0], xp3, (*rules, labels), slots['en'][1])
    common = GameSource(slots['base'][0], replace(xp3, config={'variant': base}), (art,), slots['base'][1])
    monkeypatch.setitem(kiri_locales._NAMES_LAYOUTS, variant, kiri_reopen.layout(language.name, language.rules))
    monkeypatch.setitem(kiri_locales._BASE_LAYOUTS, 'local-plain-morgana-base-en-v1',
                        (variant, kiri_reopen.layout(common.name, common.rules)))
    return common, language


def test_english_language_file_is_not_a_patch(english_pair):
    profile = _plan(kirikiri, english_pair, 'Test')
    assert profile.source_locales == ('en',)
    assert 'English patch' not in profile.description
    assert validate_plan(profile) == kirikiri.PLUGIN_IDS


def test_language_rejects_relabelled_macro(english_pair):
    common, story = english_pair
    forged = replace(story.rules[-1], codec=story.rules[-2].codec)
    with pytest.raises(GameAssetError):
        _plan(kirikiri, (common, replace(story, rules=(*story.rules[:-1], forged))), 'Test')


def test_language_rejects_wrong_base_art_projection(english_pair):
    common, story = english_pair
    forged = replace(common.rules[0], pattern='*.jpg')
    with pytest.raises(GameAssetError):
        _plan(kirikiri, (replace(common, rules=(forged,)), story), 'Test')


@pytest.mark.parametrize('changed', [
    TEXT.replace('Mia', 'Split', 1), TEXT.replace('speaker="actor"', 'speaker="new"', 1),
    TEXT.replace('untouched', 'other'), TEXT.replace('  -', ' -'), TEXT.replace('name=one', 'name=two'),
    TEXT.replace('[endmacro]', '[jump][endmacro]', 1), TEXT.replace('\r\n', '\n'),
    TEXT.replace(' -', ''), TEXT.replace('Nora', ''), TEXT.replace('txt=', 'text='),
])
def test_every_other_byte_and_group_is_pinned(doc, changed):
    with pytest.raises(FormatError):
        morgana.parse(_raw(changed), CONFIG)


def test_snapshot_and_participating_speaker_ids_are_checked(doc):
    settings = dict(CONFIG, dialect=morgana.BOOKMARKS)
    assert XP3ArchiveCodec.locale_script(names.PATH, RAW, settings)
    assert not XP3ArchiveCodec.locale_script(names.PATH, RAW + b'!', settings)
    assert not XP3ArchiveCodec.locale_script(names.PATH, RAW, dict(settings, dialect=morgana.DISPLAY))
    assert not morgana.candidate(names.PATH, RAW)
    with pytest.raises(FormatError):
        morgana.render(replace(doc, units=doc.units[1:]), {}, CONFIG)
    with pytest.raises(FormatError):
        morgana.render(doc, {'name-two': 'Other'}, CONFIG)
    with pytest.raises(FormatError):
        morgana.parse(doc.raw, dict(CONFIG, speakers=('one',)))
    with pytest.raises(FormatError):
        morgana.parse(doc.raw, dict(CONFIG, speakers=()))


def test_second_generation_reuses_stock_speaker_ids(doc, monkeypatch):
    key = ('morgana', 'en-window')
    conductor = _raw('synthetic')
    slot, raw, notice = native('en', [
        (names.PATH, RAW), ('scenario/example.ks', _raw('[one]Hello[p][cm]')),
        ('system/Conductor.tjs', conductor)])
    window = replace(slot, title=key[0], locale=key[1])
    local = 'local-' + window.variant
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'VARIANTS', {window.variant: window, local: window})
    monkeypatch.setattr(loc, 'REVISIONS', {local: window})
    monkeypatch.setitem(loc._CENTERED_MACROS, key, sha256(RAW).hexdigest())
    monkeypatch.setitem(loc._DISPLAY, key, slot.digest)
    monkeypatch.setattr(loc, '_BOOKMARK_CONDUCTORS', frozenset((sha256(conductor).hexdigest(),)))
    stream, codec = BytesIO(raw), XP3ArchiveCodec()
    cfg = {'variant': window.variant}
    index = codec.inspect(stream, cfg)
    assets, formats = providers(kirikiri.PLUGIN_IDS)
    options = kirikiri.options_for_index(slot.path, index, Binding('archive', 'vn_kirikiri:xp3', cfg),
                                         assets, stream, dict(slot=window))
    entry = kirikiri.binding(slot.path, names.PATH, RAW, frozenset(), **options)
    assert entry.config == dict(CONFIG, speakers=list(CONFIG['speakers']))
    edited = formats.render(doc, {'name-one': 'Étoile!'}, entry.config)
    assert edited == _raw(TEXT.replace('Mia', 'Étoile!'))
    for damaged in (_raw(TEXT.replace('actor', 'other')), _raw(TEXT.replace('Mia', 'two', 1))):
        out = BytesIO()
        with pytest.raises(GameAssetError):
            codec.rebuild(stream, index, {'member-000001': BytesIO(damaged)}, out, cfg)
        assert not out.getvalue()
    out = BytesIO()
    codec.rebuild(stream, index, {'member-000001': BytesIO(edited)}, out, cfg)
    fresh = XP3ArchiveCodec()
    cfg = {'variant': local}
    new = fresh.inspect(out, cfg)
    assert fresh.locale_context(out, new, cfg) == options['settings']
    undone = BytesIO()
    fresh.rebuild(out, new, {'member-000001': BytesIO(RAW)}, undone, cfg)
    assert undone.getvalue() == raw


def test_all_13_language_layouts_are_separate_from_previous_ones():
    assert set(kiri_locales._NAMES_LAYOUTS) == {s.variant for s in loc._MORGANA_WINDOW}
    assert len(names._PINS) == len(set(kiri_locales._NAMES_LAYOUTS.values())) == 13
    for variant, layout in kiri_locales._NAMES_LAYOUTS.items():
        assert len(bytes.fromhex(layout)) == 32
        assert layout != kiri_locales._LANGUAGE_LAYOUTS[variant][2]
