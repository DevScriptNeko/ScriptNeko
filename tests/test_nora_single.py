# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten synthetic data for the manual single-track Nora variation."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

from plugins.vn_kirikiri import locale_xp3, nora, nora_single as single, psb_plain
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError, GameAssetError
from test_marco_plain import _psb


def _tree():
    def row(voice=None, extra=False):
        data = [voice, None, 'Go', None if not voice else [{'name': voice}], 1, {}]
        if extra:
            data[2] = 'Go%w$wcwait;a%w$wcwait;way'
            data.extend([None, 'Goaway', 'Goaway'])
        return data

    return {'scenes': [{'lines': [['command', 'Go']], 'texts': [
        row(), row('Red'), row('Gold'), row()]},
        {'lines': [], 'texts': [
            row(), row('Blue', True), row(), row('Blue', True), *(row() for _ in range(10))]}],
        'outlines': [], 'hash': 'unchanged', 'name': 'demo'}


def test_explicit_config_no_language_no_auto_and_noop():
    raw = _psb(_tree())
    codec = KagScenario()
    cfg = single.config()
    assert cfg == {'variant': single.VARIANT}
    assert not single.is_stock(raw)
    assert not nora.candidate('test.scn', raw)
    for locale in ('ja', 'en', 'zh-CN', 'zh-TW'):
        with pytest.raises(FormatError):
            codec.parse(raw, nora.config(locale))
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 22
    assert [u.speaker for u in doc.units[:8]] == [None, 'Red', 'Gold', None, None, 'Blue', 'Blue', 'Blue']
    assert codec.render(doc, {}, cfg) == raw
    assert codec.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw


def test_separate_psb_aliases_and_update_both_parallel_fields():
    tree = _tree()
    raw = _psb(tree)
    cfg = single.config()
    doc = single.parse(raw, cfg)
    changes = {doc.units[0].key: 'Begin', doc.units[6].key: '朝', doc.units[10].key: 'Wieczór'}
    result = single.render(doc, changes, cfg)
    tree['scenes'][0]['texts'][0][2] = 'Begin'
    for pos, part in ((1, '朝'), (3, 'Wieczór')):
        row = tree['scenes'][1]['texts'][pos]
        row[2] = f'Go%w$wcwait;{part}%w$wcwait;way'
        row[7] = row[8] = f'Go{part}way'
    assert psb_plain.parse(result).root == tree
    assert single.parse(result, cfg).units == tuple(
        replace(u, source=changes.get(u.key, u.source)) for u in doc.units)
    assert single.parse(raw, cfg) == doc


@pytest.mark.parametrize('bad', [
    None, {}, {'locale': 'ja'}, {'variant': single.VARIANT, 'locale': 'en'},
    {'variant': nora.VARIANT}, {'variant': None}, {'variant': single.VARIANT, 'encoding': 'utf-8'},
])
def test_bad_configuration(bad):
    with pytest.raises(FormatError):
        single.validate_config(bad)


@pytest.mark.parametrize('bad', [None, '', '  ', '[call]', '%w$wcwait;', '\x08', 'line\nbreak', 's' * 16385])
def test_invalid_edits(bad):
    cfg = single.config()
    doc = single.parse(_psb(_tree()), cfg)
    with pytest.raises(FormatError):
        single.render(doc, {doc.units[0].key: bad}, cfg)


@pytest.mark.parametrize('change', [
    lambda root: root.update(llmap=[]),
    lambda root: root['scenes'][0].update(selects=[]),
    lambda root: root['scenes'][0]['texts'][1][3][0].update(name='Other'),
    lambda root: root['scenes'][0]['texts'][1][3].append({'name': 'Red'}),
    lambda root: root['scenes'][1]['texts'][1].__setitem__(7, 'inconsistent'),
    lambda root: root['scenes'][1]['texts'][1].__setitem__(2, 'invalid%call;'),
    lambda root: root['scenes'][1]['texts'].pop(),
    lambda root: root['scenes'][0]['texts'][1].__setitem__(2, ['Go'] * 4),
])
def test_mismatched_structures_are_refused(change):
    tree = _tree()
    change(tree)
    with pytest.raises(FormatError):
        single.parse(_psb(tree), single.config())


def test_document_snapshot_and_keys():
    cfg = single.config()
    doc = single.parse(_psb(_tree()), cfg)
    with pytest.raises(FormatError):
        single.render(doc, {'invalid': 'Text'}, cfg)
    with pytest.raises(FormatError):
        single.render(replace(doc, units=doc.units[1:]), {}, cfg)
    with pytest.raises(FormatError):
        single.render(doc, {doc.units[6].key: 's' * 16384}, cfg)


def test_archive_replay_requires_pinned_member_and_rejects_nontext_change(monkeypatch):
    cfg = single.config()
    raw = _psb(_tree())
    record = SimpleNamespace(name='sample.scn')
    slot = next(s for s in locale_xp3.SLOTS if s.title == 'nora' and s.locale == 'data')
    source = SimpleNamespace(_decoded_blocks=lambda stream, info: (raw,))
    doc = single.parse(raw, cfg)
    edited = single.render(doc, {doc.units[6].key: 'Edited'}, cfg)
    with pytest.raises(FormatError):
        single.verify_edit(raw, edited)
    with pytest.raises(GameAssetError):
        locale_xp3.verify_edit(source, None, None, record, edited, slot)
    monkeypatch.setattr(single, '_STOCK', sha256(raw).hexdigest())
    locale_xp3.verify_edit(source, None, None, record, edited, slot)
    bad = psb_plain.rewrite_paths(edited, {('scenes', 0, 'lines', 0, 1): 'Changed'})
    with pytest.raises(GameAssetError) as exc:
        locale_xp3.verify_edit(source, None, None, record, bad, slot)
    assert exc.value.code == 'document_integrity'
