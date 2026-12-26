# SPDX-License-Identifier: GPL-3.0-only
"""Hand-built PSB v3 structures, entirely synthetic."""
import math
import struct
import zlib

import pytest

from plugins.vn_kirikiri import psb_plain as public
from scriptneko.sdk import FormatError


def array(values):
    return bytes([13, len(values), 13, *values])


def sample(value=b'\x15\x00', strings=('First', 'Second'), *, cycle=False, shifts_override=False):
    # A one-character dictionary key with its own separate terminal.
    shifts = [0] * 100
    parents = [0] * 100
    shifts[0] = 2
    shifts[99] = 1
    parents[1] = 99
    if cycle:
        parents[99] = 99
    if shifts_override:
        shifts[99] = 123
    trie = array(shifts) + array(parents) + array([1])
    tree = b'\x21' + array([0]) + array([0]) + value
    offsets, body = [], bytearray()
    for s in strings:
        offsets.append(len(body))
        body.extend(s.encode('utf-8') + b'\0')
    table = array(offsets)
    tree_pos = 44 + len(trie)
    table_pos = tree_pos + len(tree)
    data = table_pos + len(table)
    chunks = data + len(body)
    fields = struct.pack('<8I', 44, 44, table_pos, data, chunks, chunks + 3, chunks + 6, tree_pos)
    return (b'PSB\0\x03\x00\0\0' + fields + struct.pack('<I', zlib.adler32(fields))
            + trie + tree + table + body + array([]) * 2)


def header(data, pos, number):
    out = bytearray(data)
    struct.pack_into('<I', out, pos, number)
    struct.pack_into('<I', out, 40, zlib.adler32(out[8:40]))
    return bytes(out)


def test_native_pool_rewrite_and_width_growth():
    raw = sample(b'\x20' + array([2, 0, 0]) + b'\x15\x00\x15\x01')
    data = public.parse(raw)
    assert list(data.root.keys()) == ['a']
    values = data.root['a']
    assert [v.index for v in values] == [1, 0, 0]
    assert all(type(v) is public.String for v in values)
    assert all(type(v) is str for v in data.strings)
    assert public.rewrite(raw, {}) == raw
    assert public.rewrite(raw, dict(enumerate(data.strings))) == raw
    for target, width in [('短', 1), ('Ł' * 200, 2), ('🐱' * 16384, 3)]:
        out = public.rewrite(raw, {0: target, 1: ''})
        text = public.parse(out)
        assert text.root == {'a': ['', target, target]}
        assert [v.index for v in text.root['a']] == [1, 0, 0]
        assert text.strings == (target, '')
        table, data, chunks, sizes, end = struct.unpack_from('<5I', out, 16)
        assert out[table + 2] == 12 + width
        assert data == table + 3 + 2 * width
        assert sizes == chunks + 3 and end == len(out)
        assert raw[44:table] == out[44:table]
        assert zlib.adler32(out[8:40]) == struct.unpack_from('<I', out, 40)[0]


@pytest.mark.parametrize('encoded,value', [
    (b'\x01', None), (b'\x02', False), (b'\x03', True), (b'\x04', 0),
    (b'\x05\xff', -1), (b'\x06\x00\x01', 256), (b'\x07\xff\xff\xff', -1),
    (b'\x1d', 0.0), (b'\x1e' + struct.pack('<f', 1.5), 1.5),
    (b'\x1f' + struct.pack('<d', -3.2), -3.2), (b'\x20'+array([]), []),
    (b'\x21'+array([])*2, {}),
])
def test_native_primitives(encoded, value):
    actual = public.parse(sample(encoded)).root['a']
    assert type(actual) is type(value)
    assert actual == value


@pytest.mark.parametrize('value', [
    b'\x15\x02', b'\x00', b'\x19\x00', b'\x0d\x00\x0d',
    b'\x20'+array([1])+b'\x01', b'\x21'+array([1])+array([0])+b'\x01',
    b'\x21'+array([0, 0])+array([0, 0])+b'\x01', b'\x20\x10\xff\xff\xff\xff\x0d',
    b'\x20'+array([0])+b'\x05', b'\x1f'+struct.pack('<d', math.nan),
    (b'\x20'+array([0]))*45+b'\x01', (b'\x20'+array([0, 0]))*21+b'\x01',
])
def test_reject_broken_values(value):
    with pytest.raises(FormatError):
        public.parse(sample(value))


def test_corrupt_envelope_and_names():
    raw = sample()
    table = struct.unpack_from('<I', raw, 16)[0]
    for value in (b'', None, bytearray(raw), raw[1:], raw[:-1], raw + b'!', sample(cycle=True),
                  sample(shifts_override=True), header(raw, 16, len(raw)), header(raw, 36, table),
                  header(raw, 20, 0xffffffff), raw[:6]+b'\x01'+raw[7:], raw[:4]+b'\x04'+raw[5:],
                  raw[:40]+bytes(4)+raw[44:], raw[:table+4]+b'\0'+raw[table+5:],
                  raw[:-1]+b'\x01', raw[:-7]+b'x'+raw[-6:],
                  sample(strings=('bad\0slot', 'test'))):
        with pytest.raises(FormatError):
            public.parse(value)


@pytest.mark.parametrize('changes', [None, {True: 'x'}, {0: b'x'}, {'slot': 'x'}, {-1: 'x'}, {2: 'x'},
                                     {0: 'x\0y'}, {1: '\ud800'}, {0: 'x' * 262145}])
def test_reject_invalid_edits(changes):
    with pytest.raises(FormatError):
        public.rewrite(sample(), changes)


def test_split_nested_shared_reference_preserves_untouched_branch_and_order():
    inner = b'\x20' + array([0, 0, 2]) + b'\x15\x00\x15\x01'
    raw = sample(b'\x20' + array([len(inner), 0, 0]) + inner + b'\x01')
    edits = {('a', 1, 0): '一', ('a', 2, 1): '二'}
    edited = public.rewrite_paths(raw, edits)
    assert edited == public.rewrite_paths(raw, dict(reversed(list(edits.items()))))
    after = public.parse(edited)
    assert after.root == {'a': [None, ['一', 'First', 'Second'], ['First', '二', 'Second']]}
    assert after.root['a'][1][1].index == after.root['a'][2][0].index == 0
    assert len(after.strings) == 4
    assert public.rewrite_paths(edited, edits) == edited


def test_split_widens_pool_count_and_references_at_256_slots():
    raw = sample(b'\x20' + array([0, 0, 0]) + b'\x15\x00', strings=('',) * 255)
    edited = public.rewrite_paths(raw, {('a', 0): 'x', ('a', 1): 'y'})
    after = public.parse(edited)
    assert len(after.strings) == 257
    assert after.root['a'] == ['x', 'y', '']
    assert [v.index for v in after.root['a']] == [255, 256, 0]
    assert edited[struct.unpack_from('<I', edited, 16)[0]] == 14
    assert zlib.adler32(edited[8:40]) == struct.unpack_from('<I', edited, 40)[0]


def test_uniform_all_references_keep_tree_unchanged():
    raw = sample(b'\x20' + array([0, 0, 2]) + b'\x15\x00\x15\x01')
    assert public.rewrite_paths(raw, {('a', 0): 'First'}) == raw
    assert public.rewrite_paths(raw, {('a', 0): 'new', ('a', 1): 'new'}) == public.rewrite(raw, {0: 'new'})
    after = public.parse(public.rewrite_paths(raw, {('a', 0): 'x', ('a', 1): 'y'}))
    assert after.root['a'] == ['x', 'y', 'Second']
    assert len(after.strings) == 3


@pytest.mark.parametrize('bad', [
    {(): 'x'}, {('b',): 'x'}, {('a', -1): 'x'}, {('a', False): 'x'},
    {('a', 0, 0): 'x'}, {('a', 1): 'x'}, {('a', 0): None}, {('a', 0): '\0'},
])
def test_reject_unknown_or_non_string_paths(bad):
    raw = sample(b'\x20' + array([0, 2]) + b'\x15\x00\x01')
    with pytest.raises(FormatError):
        public.rewrite_paths(raw, bad)
