# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic multilingual SCN documents, including deliberately shared references."""
from dataclasses import replace
import struct
import zlib

import pytest

from plugins.vn_kirikiri import marco, psb_plain
from scriptneko.sdk import FormatError


def _array(values):
    width = max(1, (max(values, default=0).bit_length() + 7) // 8)
    return bytes([14]) + struct.pack('<H', len(values)) + bytes([12 + width]) + b''.join(
        v.to_bytes(width, 'little') for v in values)


def _psb(root):
    # Test-only builder for a small subset of ASCII field names.
    keys = []
    pool = []

    def node(value):
        if type(value) is str:
            if value not in pool:
                pool.append(value)
            return bytes((21, pool.index(value)))
        if value is None:
            return b'\x01'
        if type(value) is int:
            return bytes((5, value))
        header = b'\x20'
        if type(value) is dict:
            keys.extend(key for key in value if key not in keys)
            header = b'\x21' + _array([keys.index(key) for key in value])
            value = list(value.values())
        body = bytearray()
        offsets = []
        for child in value:
            offsets.append(len(body))
            body.extend(node(child))
        return header + _array(offsets) + bytes(body)

    tree = node(root)
    shifts = [1]
    parents = [0]
    terminals = []
    index = {b'': 0}
    for key in keys:
        prefix = b''
        for byte in key.encode('ascii'):
            parent = index[prefix]
            prefix += bytes([byte])
            if prefix not in index:
                pos = shifts[parent] + byte
                index[prefix] = pos
                shifts.extend([0] * (pos + 1 - len(shifts)))
                parents.extend([0] * (pos + 1 - len(parents)))
                shifts[pos] = 128 * (len(index) - 1) + 1
                parents[pos] = parent
        pos = shifts[index[prefix]]
        shifts.extend([0] * (pos + 1 - len(shifts)))
        parents.extend([0] * (pos + 1 - len(parents)))
        parents[pos] = index[prefix]
        terminals.append(pos)
    names = _array(shifts) + _array(parents) + _array(terminals)
    offsets = []
    body = bytearray()
    for value in pool:
        offsets.append(len(body))
        body.extend(value.encode('utf-8') + b'\0')
    table = _array(offsets)
    tree_pos = 44 + len(names)
    table_pos = tree_pos + len(tree)
    data = table_pos + len(table)
    chunks = data + len(body)
    fields = struct.pack('<8I', 44, 44, table_pos, data, chunks, chunks + 3, chunks + 6, tree_pos)
    return (b'PSB\0\x03\x00\0\0' + fields + struct.pack('<I', zlib.adler32(fields))
            + names + tree + table + body + b'\x0d\x00\x0d' * 2)


def _scenario():
    localized = [['空', '空だ'], ['Sky', 'Go', ''], ['天', '去', ''], ['天', '去', ''], ['Ciel', 'Allons', '']]
    speaker = [{'name': 'base', 'voice': 'not_a_name'}]
    choice = {'storage': 'Go', 'target': '*next', 'text': '選択',
              'language': [None, {'text': 'Go'}, {'text': '去'}, {'text': '去'}, {'text': 'Allons'}]}
    scene = {'lines': [['command', 'Go']], 'texts': [
        ['base', '空', localized, speaker, 0, {}],
        ['base', '空', localized[:4], speaker * 2, 0, {}],
        [None, None, [[None, '雲'], [None, 'Cloud', ''], [None, '云', ''], [None, '雲', '']], None, 0, {}],
    ], 'selects': [choice]}
    return {'scenes': [scene], 'hash': 'unchanged', 'outlines': [], 'name': 'demo'}


def test_language_selection_and_scope():
    raw = _psb(_scenario())
    assert marco.languages(raw) == ('ja', 'en', 'zh-CN', 'zh-TW', 'fr')
    assert marco.candidate('example.scn', raw)
    assert not marco.candidate('example.ks', raw)
    assert not marco.candidate('example.scn', b'bad')
    cfg = marco.config('en')
    doc = marco.parse(raw, cfg)
    assert [(u.source, u.speaker) for u in doc.units] == [
        ('Go', 'Sky'), ('Go', None), ('Cloud', None), ('Go', None)]
    assert [u.source for u in marco.parse(raw, marco.config('fr')).units] == ['Allons', 'Allons']
    assert marco.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw
    assert marco.render(doc, {}, cfg) == raw


def test_separate_aliased_dialogue_command_and_choice_paths():
    before = _scenario()
    raw = _psb(before)
    cfg = marco.config('en')
    doc = marco.parse(raw, cfg)
    changes = {doc.units[0].key: 'Chodźmy', doc.units[3].key: 'Jeszcze raz'}
    edited = marco.render(doc, changes, cfg)
    before['scenes'][0]['texts'][0][2][1] = ['Sky', 'Chodźmy', '']
    before['scenes'][0]['selects'][0]['language'][1]['text'] = 'Jeszcze raz'
    assert psb_plain.parse(edited).root == before
    assert [u.source for u in marco.parse(edited, cfg).units] == [
        'Chodźmy', 'Go', 'Cloud', 'Jeszcze raz']
    assert marco.parse(edited, marco.config('ja')).units == marco.parse(raw, marco.config('ja')).units


def test_no_speaker_from_voice_or_unverified_identity():
    source = _scenario()
    source['scenes'][0]['texts'][0][3][0]['name'] = 'other'
    raw = _psb(source)
    assert all(u.speaker is None for u in marco.parse(raw, marco.config('en')).units)


def test_control_like_source_is_opaque():
    source = _scenario()
    source['scenes'][0]['texts'][0][2][1][1] = '[p]'
    raw = _psb(source)
    assert [u.source for u in marco.parse(raw, marco.config('en')).units] == ['Cloud', 'Go']


@pytest.mark.parametrize('bad', ['[p]', 'a\nb', 'a\0b', '%macro', 'a\\b', None, '', '  ', 'a' * 16385])
def test_control_injection_and_invalid_targets(bad):
    raw = _psb(_scenario())
    cfg = marco.config('ja')
    doc = marco.parse(raw, cfg)
    with pytest.raises(FormatError):
        marco.render(doc, {doc.units[0].key: bad}, cfg)


@pytest.mark.parametrize('settings', [
    None, {}, {'locale': 'ja'}, {'locale': 'unknown', 'variant': 'marco-plain-v1'},
    {'locale': 'ja', 'variant': 'other'}, {'locale': 'ja', 'variant': 'marco-plain-v1', 'extra': []},
])
def test_reject_unknown_configs(settings):
    with pytest.raises(FormatError):
        marco.validate_config(settings)


def test_state_and_language_must_match():
    raw = _psb(_scenario())
    cfg = marco.config('ja')
    doc = marco.parse(raw, cfg)
    with pytest.raises(FormatError):
        marco.render(doc, {}, marco.config('en'))
    with pytest.raises(FormatError):
        marco.render(replace(doc, state=None), {}, cfg)
    with pytest.raises(FormatError):
        marco.render(doc, {'unknown': 'ignore'}, cfg)
    with pytest.raises(FormatError):
        marco.parse(_psb({'scenes': []}), cfg)


def _escaped():
    source = _scenario()
    for row in source['scenes'][0]['texts'][:2]:
        row[2][1] = ['Sky', r'10\%', '', '10%']
    return source


def test_linked_literal_and_display_copy_are_rebuilt_in_isolation():
    source = _escaped()
    raw = _psb(source)
    cfg = marco.config('en')
    doc = marco.parse(raw, cfg)
    assert doc.units[0].source == doc.units[1].source == '10%'
    assert marco.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw
    edited = marco.render(doc, {doc.units[0].key: 'Now 15%'}, cfg)
    expected = _escaped()
    expected['scenes'][0]['texts'][0][2][1] = ['Sky', r'Now 15\%', '', 'Now 15%']
    assert psb_plain.parse(edited).root == expected
    assert [u.source for u in marco.parse(edited, cfg).units] == ['Now 15%', '10%', 'Cloud', 'Go']


@pytest.mark.parametrize('bad', ['10', '10%%', r'10\%', '10%[p]', '10%\\', '10%\n', '%'])
def test_literal_percent_requires_exactly_one_non_command_percent(bad):
    cfg = marco.config('en')
    doc = marco.parse(_psb(_escaped()), cfg)
    with pytest.raises(FormatError):
        marco.render(doc, {doc.units[0].key: bad}, cfg)


@pytest.mark.parametrize('cell', [
    ['Sky', r'10\%', 'extra', '10%'], ['Sky', r'10\%', '', '11%'],
    ['Sky', '10%', '', '10%'], ['Sky', '10', 'extra'], ['Sky', '[tag]10', '10', '10'],
])
def test_uncertain_derived_fields_stay_opaque(cell):
    source = _escaped()
    for row in source['scenes'][0]['texts'][:2]:
        row[2][1] = cell
    doc = marco.parse(_psb(source), marco.config('en'))
    assert [u.source for u in doc.units] == ['Cloud', 'Go']


def _ruby(suffix='残り'):
    source = _scenario()
    pad = '\u3000' * 3
    reads = [pad + x for x in ('ア', 'イ', 'ウ', 'エ')]
    base = '天地空海'
    full = ''.join(f'[{r}]{x}' for r, x in zip(reads, base, strict=True))
    row = source['scenes'][0]['texts'][0]
    row[2][0] = ['空', *(f'「{p}{suffix}」' for p in (full, ''.join(reads), base))]
    return source


def test_ruby_suffix_only_with_exact_triplet():
    raw = _psb(_ruby())
    cfg = marco.config('ja')
    assert marco.validate_config(cfg) is None
    doc = marco.parse(raw, cfg)
    unit = doc.units[0]
    assert unit.source == '残り' and unit.key.endswith('-ruby-tail') and unit.speaker == '空'
    assert marco.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw
    edited = marco.render(doc, {unit.key: 'dalsza część'}, cfg)
    assert psb_plain.parse(edited).root == _ruby('dalsza część')
    assert marco.parse(edited, cfg).units[0].source == 'dalsza część'


@pytest.mark.parametrize('bad', [' ', '', '」', '「text', '[tag]0', '[x]', 'a%z', '\n', 'x' * 16384])
def test_ruby_tail_rejects_empty_or_changed_markup(bad):
    cfg = marco.config('ja')
    doc = marco.parse(_psb(_ruby()), cfg)
    with pytest.raises(FormatError):
        marco.render(doc, {doc.units[0].key: bad}, cfg)


@pytest.mark.parametrize('field', [1, 2, 3])
def test_inconsistent_ruby_reading_or_display_is_not_exposed(field):
    sample = _ruby()
    cell = sample['scenes'][0]['texts'][0][2][0]
    cell[field] = cell[field].replace('残', '他')
    doc = marco.parse(_psb(sample), marco.config('ja'))
    assert all(not u.key.endswith('-ruby-tail') for u in doc.units)
    assert len(doc.units) == 3
