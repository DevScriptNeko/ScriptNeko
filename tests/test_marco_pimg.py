# SPDX-License-Identifier: GPL-3.0-only
"""Entirely synthetic PSB v3 PIMG containers with shared TLG5 layers."""
from dataclasses import replace
import struct
import zlib

import pytest

from plugins.vn_kirikiri import pimg_layers as pimg, seven_days_layer_codec as codec, tlg5
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def _array(values):
    width = max(1, (max(values, default=0).bit_length() + 7) // 8)
    return bytes([13, len(values), 12 + width]) + b''.join(v.to_bytes(width, 'little') for v in values)


def _trie(keys):
    # Allocate disjoint base + letter slots. The zero letter terminates a key.
    nodes = {}
    for key in keys:
        branch = nodes
        for letter in key.encode('ascii') + b'\0':
            branch = branch.setdefault(letter, {})
    used, terminal = {0: (0, 0)}, {}

    def visit(branch, prefix, slot, parent):
        shift = 1
        while any(shift + k in used for k in branch):
            shift += 1
        used[slot] = (shift, parent)
        for letter in branch:
            used[shift + letter] = (0, slot)
        for letter, child in branch.items():
            if letter:
                visit(child, prefix + chr(letter), shift + letter, slot)
            else:
                terminal[prefix] = shift

    visit(nodes, '', 0, 0)
    pairs = [used.get(i, (0, 0)) for i in range(max(used) + 1)]
    return (_array([a for a, _ in pairs]) + _array([b for _, b in pairs])
            + _array([terminal[k] for k in keys]))


def _zero_tlg(width=32, height=4):
    assert width == 32 and height in (4, 32)
    # A reference to the initial zero-filled dictionary expands 128 bytes.
    channel = struct.pack('<BI', 0, 4) + bytes([1, 0, 240, 110])
    block = channel * 4
    count = height // 4
    return (tlg5.RAW + struct.pack('<BIII', 4, width, height, 4)
            + struct.pack('<I', len(block)) * count + block * count)


def _sample(*, no_direct=False, broken_alias=False, mismatch=False, bad_ref=False):
    keys = ['height', 'width', 'layers', 'layer_id', 'layer_type', 'same_image', 'name',
            '1.tlg', '2.tlg', '3.tlg', '4.tlg']

    def pack(value):
        if type(value) is bytes:
            return value
        if type(value) is int:
            return b'\x05' + value.to_bytes(1, 'little', signed=True)
        data, offsets = bytearray(), []
        for child in value.values() if type(value) is dict else value:
            offsets.append(len(data))
            data.extend(pack(child))
        prefix = (b'\x21' + _array([keys.index(key) for key in value])
                  if type(value) is dict else b'\x20')
        return prefix + _array(offsets) + data

    def layer(i, w=32, h=4, t=0, **extra):
        return dict(layer_id=i, layer_type=t, width=w, height=h, name=b'\x15\x00', **extra)

    layers = [layer(1), layer(2), layer(3), layer(4, 0, 0), layer(5, same_image=99 if broken_alias else 2),
              layer(-1), layer(6, 0, 0, 2)]
    if no_direct:
        layers += [layer(7, same_image=1), layer(8, same_image=3)]
    if mismatch:
        layers[0]['width'] = 1
    root = dict(height=4, width=32, layers=layers)
    root.update({f'{i+1}.tlg': bytes([25, i]) for i in range(4)})
    if bad_ref:
        root['3.tlg'] = bytes([25, 0])
    names, tree = _trie(keys), pack(root)
    tree_pos = 44 + len(names)
    table_pos = tree_pos + len(tree)
    strings = _array([0])
    string_pos = table_pos + len(strings)
    text = b'synthetic\0'
    chunks_pos = string_pos + len(text)
    offsets, lengths, body = [], [], bytearray()
    for block in [_zero_tlg()] * 3 + [_zero_tlg(height=32)]:
        body.extend(bytes((-len(body)) % 4))
        offsets.append(len(body))
        lengths.append(len(block))
        body.extend(block)
    offsets, lengths = _array(offsets), _array(lengths)
    lengths_pos = chunks_pos + len(offsets)
    payload = (lengths_pos + len(lengths) + 3) & ~3
    header = struct.pack('<8I', 44, 44, table_pos, string_pos, chunks_pos, lengths_pos, payload, tree_pos)
    return (b'PSB\0\x03\x00\0\0' + header + struct.pack('<I', zlib.adler32(header)) + names + tree
            + strings + text + offsets + lengths + bytes(payload - lengths_pos - len(lengths)) + body)


CFG = {'variant': 'marco-pimg-tlg5-v1'}


def test_pimg_multiple_edits_relocate_unchanged_shared_images():
    raw = _sample()
    api = codec.SevenDaysLayers()
    source = pimg.inspect(raw)
    assert source.editable == (0, 2)
    assert source.pixels == 32 * (4 * 3 + 32)
    doc = api.decode(raw, CFG)
    assert [f.frame_id for f in doc.frames] == ['layer-0', 'layer-2']
    assert api.encode(doc, {}, CFG) == raw
    assert api.encode(doc, {f.frame_id: f.png for f in doc.frames}, CFG) == raw
    red = bytes([255, 0, 0, 255]) * 128
    green = bytes([0, 255, 0, 255]) * 128
    edits = {'layer-0': encode_rgba_png(32, 4, red), 'layer-2': encode_rgba_png(32, 4, green)}
    out = api.encode(doc, edits, CFG)
    assert out == api.encode(doc, dict(reversed(list(edits.items()))), CFG)
    pimg.verify_edit(raw, out)
    after = pimg.inspect(out)
    assert after.payload > source.payload
    assert source.links == after.links
    assert all(start % 4 == 0 for start, _ in after.spans)
    for i in (1, 3):
        a, b = source.spans[i]
        u, v = after.spans[i]
        assert a != u and raw[a:b] == out[u:v]
    fresh = api.decode(out, CFG)
    assert [decode_png_rgba(f.png)[2] for f in fresh.frames] == [red, green]


@pytest.mark.parametrize('bad', ['no_direct', 'broken_alias', 'bad_ref', 'mismatch'])
def test_reject_unsafe_layer_trees(bad):
    with pytest.raises(GameAssetError):
        codec.SevenDaysLayers().decode(_sample(**{bad: True}), CFG)


@pytest.mark.parametrize('slot', [1, 3, 4, True, -1, '0'])
def test_reject_locked_and_unknown_slots(slot):
    with pytest.raises(GameAssetError):
        pimg.rewrite(_sample(), {slot: bytes(512)})


def test_refuse_tampering_and_inconsistent_snapshot():
    raw = _sample()
    api = codec.SevenDaysLayers()
    doc = api.decode(raw, CFG)
    with pytest.raises(GameAssetError):
        api.encode(replace(doc, frames=doc.frames[::-1]), {}, CFG)
    with pytest.raises(GameAssetError):
        api.encode(doc, {'layer-1': doc.frames[0].png}, CFG)
    with pytest.raises(GameAssetError):
        api.encode(doc, {'layer-0': encode_rgba_png(1, 1, bytes(4))}, CFG)
    with pytest.raises(GameAssetError):
        api.decode(raw, {'variant': 'marco-pimg-tlg5-v1', 'other': True})
    with pytest.raises(GameAssetError):
        pimg.verify_edit(raw, raw.replace(b'synthetic\0', b'synthetiC\0'))
    # Even a well-formed alternate encoding of unchanged pixels is not an edit.
    layout = pimg.inspect(raw)
    native = tlg5.decode(_zero_tlg())
    recoded = tlg5.encode(native, native.pixels)
    with pytest.raises(GameAssetError):
        pimg.verify_edit(raw, pimg._assemble(raw, layout, {0: recoded}))
    with pytest.raises(GameAssetError):
        pimg.verify_edit(raw, pimg._assemble(raw, layout, {1: recoded}))
    for broken in (raw[:-1], raw + b'X', raw[:6]+b'\x01'+raw[7:], raw[:40]+bytes(4)+raw[44:]):
        with pytest.raises(GameAssetError):
            pimg.inspect(broken)


@pytest.mark.parametrize('version', [1, 2])
def test_original_photoshop_layer_variant_is_unchanged(version):
    # One 1x1 RGB layer in the original Seven Days PSD or PSB representation.
    size_width = 4 if version == 1 else 8
    header = struct.pack('>4sH6sHIIHH', b'8BPS', version, bytes(6), 3, 1, 1, 8, 3)
    record = struct.pack('>hiiiiH', 1, 0, 0, 1, 1, 3)
    record += b''.join(struct.pack('>h', ch) + (3).to_bytes(size_width, 'big') for ch in range(3))
    record += b'8BIMnorm' + bytes([255, 0, 0, 0]) + bytes(4)
    record += b'\x00\x00A\x00\x00B\x00\x00C'
    record += bytes((-len(record)) % (size_width // 2))
    inner = len(record).to_bytes(size_width, 'big') + record
    raw = header + bytes(8) + len(inner).to_bytes(size_width, 'big') + inner + b'\x00\x00ABC'
    api = codec.SevenDaysLayers()
    cfg = {'variant': 'seven-days-psd-psb-layer-local-rgba-v1'}
    doc = api.decode(raw, cfg)
    assert decode_png_rgba(doc.frames[0].png) == (1, 1, b'ABC\xff')
    assert api.encode(doc, {}, cfg) == raw
    edited = api.encode(doc, {'layer-0': encode_rgba_png(1, 1, b'XYZ\xff')}, cfg)
    assert decode_png_rgba(api.decode(edited, cfg).frames[0].png) == (1, 1, b'XYZ\xff')
    with pytest.raises(GameAssetError):
        api.decode(raw, CFG)
    with pytest.raises(GameAssetError):
        api.decode(_sample(), cfg)
