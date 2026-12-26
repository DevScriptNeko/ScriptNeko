# SPDX-License-Identifier: GPL-3.0-only
"""Replay complete independently verified language archives. Synthetic data only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana_hint, morgana_window
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_locales as lc, kiri_reopen
from scriptneko.vn_auto.scan import scan, validate_plan
from test_morgana_plain import _marker, _raw
from test_morgana_window import template as template
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import native
from test_vn_auto_xp3_plain import NEW_PNG, PNG


def _scene(text):
    return _raw('[2actor]\r\n' + text + '[p][cm]\r\n')


def _export(payload, variant, changes):
    reader = XP3ArchiveCodec()
    source = BytesIO(payload)
    config = {'variant': variant}
    index = reader.inspect(source, config)
    output = BytesIO()
    reader.rebuild(source, index, {key: BytesIO(data) for key, data in changes.items()}, output, config)
    return output.getvalue()


@pytest.fixture(params=('morgana', 'requiem'))
def edition(request, tmp_path, monkeypatch, template):
    title = request.param
    hint = ';closeButtonHint = "Close";\r\n'
    monkeypatch.setattr(morgana_hint, '_TEMPLATES', frozenset({sha256(hint.replace('Close', '\0').encode()).hexdigest()}))
    base, common, notice = native('base', [('shared.png', PNG)])
    entry, raw, same = native('en', [('scenario/macro.ks', _raw(_marker())),
                                     ('scenario/sample.ks', _scene('First')),
                                     (morgana_hint.PATH, _raw(hint)), (morgana_window.PATH, _raw(template)),
                                     ('title.png', PNG), ('unrelated.tjs', b'unchanged')])
    assert notice == same
    base, entry = (replace(s, title=title) for s in (base, entry))
    window = replace(entry, locale='en-window', stories=3)
    local = 'local-' + window.variant
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'SLOTS', (base, entry))
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'REVISIONS', {local: window})
    monkeypatch.setattr(loc, 'VARIANTS', {base.variant: base, window.variant: window, local: window, entry.variant: entry})
    for pins in (lc._MORGANA_UI, lc._MORGANA_WINDOW):
        monkeypatch.setitem(pins, title, {s.locale: (s.path, s.digest) for s in (base, entry)})
    monkeypatch.delitem(lc._LANGUAGE_LAYOUTS, window.variant)
    (tmp_path / base.path).write_bytes(common)
    (tmp_path / entry.path).write_bytes(raw)
    result = scan(tmp_path, providers, target_locale='pl', source_locale='en')
    assert result.profile and validate_plan(result.profile)
    story, = (s for s in result.profile.sources if s.name == entry.path)
    pin = kiri_reopen.layout(story.name, story.rules)
    monkeypatch.setitem(lc._LANGUAGE_LAYOUTS, window.variant, (entry.path, entry.digest, pin))
    return window, raw, local


def test_second_generation_and_complete_undo(tmp_path, edition):
    slot, raw, local = edition
    mixed = _export(raw, slot.variant, {'member-000002': _scene('First edit'), 'member-000005': NEW_PNG})
    assert mixed != raw and _export(mixed, local, {}) == mixed
    assert _export(mixed, local, {'member-000005': NEW_PNG}) == mixed
    second = _export(mixed, local, {'member-000002': _scene('Second edit')})
    assert second == _export(raw, slot.variant, {'member-000002': _scene('Second edit'), 'member-000005': NEW_PNG})
    restored = _export(second, local, {'member-000002': _scene('First'), 'member-000005': PNG})
    assert restored == raw == _export(restored, local, {})
    assert _export(restored, local, {'member-000005': NEW_PNG}) == _export(raw, slot.variant, {'member-000005': NEW_PNG})
    solo = tmp_path / 'isolated'
    solo.mkdir()
    for data in (raw, mixed, second, restored):
        (solo / slot.path).write_bytes(data)
        result = scan(solo, providers, source_locale='en', target_locale='pl')
        assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
        assert (result.lines, result.speaker_lines, result.images) == (9, 1, 1)
        source, = result.profile.sources
        assert source.archive.config['variant'] == (slot.variant if data == raw else local)
        assert ('Edited KAG archive' in result.profile.description) == (data != raw)
        assert source.sha256 == result.evidence[0]['noop_sha256'] == sha256(data).hexdigest()


def test_full_installation_and_sealed_locale_plan(tmp_path, edition):
    slot, raw, local = edition
    mixed = _export(raw, slot.variant, {'member-000002': _scene('Edited'), 'member-000005': NEW_PNG})
    (tmp_path / slot.path).write_bytes(mixed)
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert (result.lines, result.speaker_lines, result.images) == (9, 1, 2)
    assert validate_plan(result.profile) == ('vn_kirikiri',)
    story, = (s for s in result.profile.sources if s.name == slot.path)
    assert story.archive.config['variant'] == local
    assert story.sha256 == sha256(mixed).hexdigest() != slot.digest
    assert not scan(tmp_path, providers, source_locale='ja', target_locale='pl').profile
    assert not scan(tmp_path, providers, target_locale='pl').profile
    for bad in (replace(story, rules=story.rules[:-1]), replace(story, name='data_fr.xp3'),
                replace(story, sha256=slot.digest), replace(story, archive=replace(story.archive, version='1.0.1')),
                replace(story, archive=replace(story.archive, config={'variant': slot.variant}))):
        with pytest.raises(GameAssetError):
            lc.localized_language((bad,))
    (tmp_path / 'other.xp3').write_bytes(raw)
    assert not scan(tmp_path, providers, source_locale='en', target_locale='pl').profile


def test_only_pinned_source_and_permitted_members(tmp_path, edition, monkeypatch):
    slot, raw, local = edition
    mixed = _export(raw, slot.variant, {'member-000002': _scene('Edited')})
    for invalid in (mixed + b'!', mixed[:41] + b'X' + mixed[42:], mixed[:len(raw)], mixed[:-1]):
        with pytest.raises(GameAssetError):
            _export(invalid, local, {})
    for key, value in (('member-000002', _raw('[evil]\r\nH[p][cm]\r\n')), ('member-000006', b'changed')):
        with pytest.raises(GameAssetError):
            _export(mixed, local, {key: value})
    monkeypatch.setitem(loc._SHARED, slot.variant, frozenset({5}))
    with pytest.raises(GameAssetError):
        _export(mixed, local, {'member-000005': NEW_PNG})
    first = _export(raw, slot.variant, {'member-000005': NEW_PNG})
    with pytest.raises(GameAssetError):
        _export(first, local, {})
    (tmp_path / slot.path).write_bytes(first)
    assert not scan(tmp_path, providers, source_locale='en', target_locale='pl').profile


def test_all_reviewed_language_layouts_are_paired_once():
    assert len(loc.REVISIONS) == len(lc._LANGUAGE_LAYOUTS) == 16
    for variant, slot in loc.REVISIONS.items():
        name, digest, layout = lc._LANGUAGE_LAYOUTS[slot.variant]
        assert name == slot.path and digest == slot.digest and len(layout) == 64
        assert variant == 'local-' + slot.variant and loc.VARIANTS[variant] == slot
        assert not lc.local_variant(slot)
        assert not lc.local_variant(replace(slot, digest='f' * 64))
        changed = replace(slot, digest='f' * 64, revision_of=slot.digest)
        assert lc.local_variant(changed) and lc.original_slot(changed) == slot
        assert lc.archive_spec(changed).config == {'variant': variant}
        assert loc.shared_keys(variant) == loc.shared_keys(slot.variant)
    assert sum(len(loc.shared_keys(variant)) for variant in loc.REVISIONS) == 26
