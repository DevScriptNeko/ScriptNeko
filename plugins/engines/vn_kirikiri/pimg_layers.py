# SPDX-License-Identifier: GPL-3.0-only
"""Clear PSB v3 PIMG with aligned four-channel TLG5.

Only unshared physical slots are editable. Other slots remain read-only.
Format reference: UlyssesWu/FreeMote d87be1f3b8458c81822825fd6d56123d4df860b4
FreeMote.Psb/Psb.cs, lines 364-368 (chunk offset and size arrays).
"""
from dataclasses import dataclass
import struct
import zlib

from scriptneko.sdk import FormatError, GameAssetError, ImageFrame, encode_rgba_png

from . import psb_plain as ps, tlg5

_MAX_FILE = 32 * 1024**2
_MAX_PIXELS = 16_000_000


def _check(ok):
    if not ok:
        raise GameAssetError('layout', 'Invalid or unsupported PIMG layer layout')


class _Ref(int):
    """Distinguish a PSB resource reference from a numeric value."""


class _LayerTree(ps._Tree):
    def read(self, start, end, depth=0):
        _check(start < end)
        tag = self.raw[start]
        if 25 <= tag <= 28:
            self.remaining -= 1
            _check(depth <= 40 and self.remaining >= 0 and end - start == tag - 23)
            return _Ref(int.from_bytes(self.raw[start + 1:end], 'little')), 1
        return super().read(start, end, depth)


@dataclass(frozen=True)
class Layout:
    table: int
    lengths: int
    payload: int
    spans: tuple
    # (index in layers, slot, kind). No names or script data are retained.
    links: tuple
    editable: tuple
    pixels: int


def _links(raw, header, spans):
    _, names, table, data, chunks, _, _, tree, _ = header
    offsets, end = ps._array(raw, table, data, 4096)
    _check(end == data and offsets and offsets[0] == 0)
    strings = []
    for a, b in zip(offsets, offsets[1:] + (chunks - data,)):
        _check(0 <= a < b <= chunks - data and b - a <= 4096)
        value = raw[data + a:data + b]
        _check(value[-1] == 0 and 0 not in value[:-1])
        strings.append(ps._utf8(value[:-1]))
    root, _ = _LayerTree(raw, ps._keys(raw, names, tree), strings).read(tree, table)
    _check(type(root) is dict and type(root.get('layers')) is list and len(root['layers']) <= 8192)
    refs = {key: int(v) for key, v in root.items() if type(v) is _Ref}
    _check(set(root) - refs.keys() == {'width', 'height', 'layers'})
    _check(all(type(root[k]) is int and 0 < root[k] <= 8192 for k in ('width', 'height')))
    _check(sorted(refs.values()) == list(range(len(spans))))
    links, matched = [], set()
    for i, layer in enumerate(root['layers']):
        _check(type(layer) is dict and len(layer) <= 16 and all(type(layer.get(k)) is int
                                           for k in ('layer_type', 'layer_id', 'width', 'height')))
        _check(not any(isinstance(v, (_Ref, dict, list)) for v in layer.values()))
        ident = layer['layer_id']
        kind = layer['layer_type']
        _check(kind in (0, 2))
        if ident < 0 or kind == 2:
            _check('same_image' not in layer and f'{ident}.tlg' not in refs)
            links.append((i, None, 'group' if kind == 2 else 'negative_id'))
            continue
        target = layer.get('same_image', ident)
        _check(type(target) is int and f'{target}.tlg' in refs)
        slot = refs[f'{target}.tlg']
        shape = struct.unpack_from('<II', raw, spans[slot][0] + 12)
        declared = (layer['width'], layer['height'])
        if 'same_image' in layer:
            _check(shape == declared and f'{ident}.tlg' not in refs)
            relation = 'shared'
        else:
            _check(slot not in matched)
            matched.add(slot)
            relation = 'direct'
            if declared != shape:
                _check(declared == (0, 0) and shape == (32, 32))
                relation = 'zero_bounds'
        links.append((i, slot, relation))
    _check(matched == set(range(len(spans))))
    return tuple(links)


def inspect(raw):
    """Validate metadata and block framing, without decompressing pixels."""
    try:
        return _inspect(raw)
    except (FormatError, struct.error) as error:
        raise GameAssetError('layout', 'Invalid PIMG metadata') from error


def _inspect(raw):
    _check(type(raw) is bytes and 44 <= len(raw) <= _MAX_FILE and raw[:8] == b'PSB\0\x03\x00\0\0')
    header = struct.unpack_from('<9I', raw, 8)
    size, names, table, data, chunks, lengths, payload, tree, check = header
    _check(zlib.adler32(raw[8:40]) == check)
    _check(size == names == 44 < tree < table < data <= chunks < lengths < payload < len(raw))
    _check(chunks < 8 * 1024**2)
    off, x = ps._array(raw, chunks, lengths, 256)
    lens, y = ps._array(raw, lengths, payload, 256)
    _check(x == lengths and (y + 3) & ~3 == payload and not any(raw[y:payload]))
    spans, pixels, end = [], 0, payload
    _check(off and len(off) == len(lens))
    for distance, length in zip(off, lens):
        a = payload + distance
        _check(a == (end + 3) & ~3 and 28 <= length <= len(raw) - a and not any(raw[end:a]))
        _check(raw.startswith(tlg5.RAW + b'\x04', a))
        width, height, rows = struct.unpack_from('<III', raw, a + 12)
        _check(0 < width <= 8192 and 0 < height <= 8192 and rows == 4)
        pixels += width * height
        _check(tlg5.pimg_shape(width, height) and pixels <= _MAX_PIXELS)
        end = a + length
        spans.append((a, end))
    _check(end == len(raw))
    links = _links(raw, header, spans)
    shared = {slot for _, slot, relation in links if relation == 'shared'}
    editable = tuple(sorted(slot for _, slot, relation in links
                            if relation == 'direct' and slot not in shared))
    _check(editable)
    return Layout(chunks, lengths, payload, tuple(spans), links, editable, pixels)


def frames(raw):
    """Project independent physical slots only, preserving stable native IDs."""
    layout = inspect(raw)
    result = []
    for slot in layout.editable:
        start, end = layout.spans[slot]
        native = tlg5.decode(raw[start:end], pimg=True)
        png = encode_rgba_png(native.width, native.height, native.pixels)
        result.append(ImageFrame(f'layer-{slot}', png, native.width, native.height))
    return tuple(result)


def _assemble(raw, layout, blocks):
    """Use deterministic alignment, widening offset/length entries as needed."""
    distances, sizes = [], []
    cursor = 0
    for i, (start, end) in enumerate(layout.spans):
        cursor = (cursor + 3) & ~3
        distances.append(cursor)
        size = len(blocks[i]) if i in blocks else end - start
        sizes.append(size)
        cursor += size
    result = bytearray(raw[:layout.table])
    result.extend(ps._encoded_array(distances, raw, layout.table))
    lengths = len(result)
    result.extend(ps._encoded_array(sizes, raw, layout.lengths))
    result.extend(bytes((-len(result)) % 4))
    payload = len(result)
    _check(payload + cursor <= _MAX_FILE)
    struct.pack_into('<II', result, 28, lengths, payload)
    struct.pack_into('<I', result, 40, zlib.adler32(result[8:40]))
    original = memoryview(raw)
    for i, (start, end) in enumerate(layout.spans):
        result.extend(bytes((-len(result)) % 4))
        result.extend(blocks[i] if i in blocks else original[start:end])
    return bytes(result)


def rewrite(raw, changes):
    """Commit a batch of physical slot -> RGBA changes, validating the result."""
    layout = inspect(raw)
    _check(type(changes) is dict and len(changes) <= len(layout.editable))
    blocks = {}
    total = 0
    for slot, pixels in changes.items():
        _check(type(slot) is int and slot in layout.editable and type(pixels) is bytes)
        a, b = layout.spans[slot]
        before = tlg5.decode(raw[a:b], pimg=True)
        _check(len(pixels) == len(before.pixels))
        if pixels == before.pixels:
            continue
        blocks[slot] = tlg5.encode(before, pixels, pimg=True)
        total += len(blocks[slot])
        _check(total <= _MAX_FILE)
    if not blocks:
        return raw
    output = _assemble(raw, layout, blocks)
    fresh = inspect(output)
    _check(layout.links == fresh.links and len(layout.spans) == len(fresh.spans))
    for i, ((a, b), (u, v)) in enumerate(zip(layout.spans, fresh.spans)):
        if i in blocks:
            _check(tlg5.decode(output[u:v], pimg=True).pixels == changes[i])
        else:
            _check(memoryview(raw)[a:b] == memoryview(output)[u:v])
    return output


def verify_edit(before, after):
    """Require a byte-exact reconstruction from the changed editable pixels."""
    source = inspect(before)
    target = inspect(after)
    _check(source.links == target.links and len(source.spans) == len(target.spans))
    _check(source.table == target.table and before[44:source.table] == after[44:target.table])
    changes = {}
    for i, ((a, b), (u, v)) in enumerate(zip(source.spans, target.spans)):
        if memoryview(before)[a:b] == memoryview(after)[u:v]:
            continue
        _check(i in source.editable)
        changes[i] = tlg5.decode(after[u:v], pimg=True).pixels
    _check(rewrite(before, changes) == after)
