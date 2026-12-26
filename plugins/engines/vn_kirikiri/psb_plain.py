# SPDX-License-Identifier: GPL-3.0-only
"""Resource-free, clear PSB v3 scenarios. Edits are limited to text values."""
from dataclasses import dataclass
import math
import struct
import zlib

from scriptneko.sdk import FormatError

_MAX_FILE = 8 * 1024**2
_MAX_NODES = 400000
_MAX_EXPANDED = 1000000
_MAX_STRINGS = 65536
_MAX_TEXT = 256 * 1024
_HEADER = struct.Struct('<4sHH9I')
_EMPTY_RESOURCES = b'\x0d\x00\x0d' * 2


class String(str):
    """A value with its original pool reference. Dictionary keys are plain str."""
    __slots__ = ('index',)

    def __new__(cls, value, index):
        out = str.__new__(cls, value)
        out.index = index
        return out


@dataclass(frozen=True)
class Parsed:
    root: dict
    strings: tuple


def _need(condition):
    if not condition:
        raise FormatError('syntax', 'Invalid or unsupported plain PSB v3 structure')


def _utf8(raw):
    try:
        return raw.decode('utf-8')
    except UnicodeError:
        raise FormatError('encoding', 'PSB text must be valid UTF-8') from None


def _array(raw, pos, end, maximum):
    """Unsigned count followed by fixed-size unsigned elements."""
    _need(pos < end)
    width = raw[pos] - 12
    _need(1 <= width <= 4 and pos + width + 2 <= end)
    count = int.from_bytes(raw[pos + 1:pos + 1 + width], 'little')
    unit = raw[pos + 1 + width] - 12
    pos += width + 2
    tail = pos + unit * count
    _need(count <= maximum and 1 <= unit <= 4 and tail <= end)
    if unit == 3:
        values = tuple(int.from_bytes(raw[j:j + 3], 'little') for j in range(pos, tail, 3))
    else:
        values = struct.unpack_from(f'<{count}' + {1: 'B', 2: 'H', 4: 'I'}[unit], raw, pos)
    return values, tail


def _keys(raw, start, end):
    shifts, pos = _array(raw, start, end, 32768)
    parents, pos = _array(raw, pos, end, 32768)
    terminals, pos = _array(raw, pos, end, 4096)
    _need(pos == end and len(shifts) == len(parents))
    names = []
    for terminal in terminals:
        _need(terminal < len(parents))
        node = parents[terminal]
        _need(0 < node < len(parents) and shifts[node] == terminal)
        path = bytearray()
        while node:
            parent = parents[node]
            _need(parent < len(shifts) and len(path) < 256)
            char = node - shifts[parent]
            _need(0 < char < 256)
            path.append(char)
            node = parent
        names.append(_utf8(path[::-1]))
    _need(len(set(names)) == len(names))
    return names


class _Tree:
    def __init__(self, raw, names, strings):
        self.raw = raw
        self.names = names
        self.pool = [String(value, i) for i, value in enumerate(strings)]
        self.remaining = _MAX_NODES
        self.edges = _MAX_EXPANDED

    def read(self, start, end, depth=0):
        self.remaining -= 1
        if depth > 40 or self.remaining < 0:
            raise FormatError('limit', 'PSB tree exceeds traversal budget')
        _need(start < end)
        raw = self.raw
        tag = raw[start]
        pos = start + 1
        width = end - pos
        if tag in (1, 2, 3, 4, 29):
            _need(width == 0)
            return (0.0 if tag == 29 else (None, False, True, 0)[tag - 1]), 1
        if 5 <= tag <= 12:
            _need(width == tag - 4)
            return int.from_bytes(raw[pos:end], 'little', signed=True), 1
        if 21 <= tag <= 24:
            _need(width == tag - 20)
            at = int.from_bytes(raw[pos:end], 'little')
            _need(at < len(self.pool))
            return self.pool[at], 1
        if tag in (30, 31):
            _need(width == (4 if tag == 30 else 8))
            value = struct.unpack_from('<f' if tag == 30 else '<d', raw, pos)[0]
            _need(math.isfinite(value))
            return value, 1
        _need(tag in (32, 33))
        if tag == 33:
            keys, pos = _array(raw, pos, end, len(self.names))
            _need(len(set(keys)) == len(keys) and all(k < len(self.names) for k in keys))
        offsets, pos = _array(raw, pos, end, min(self.edges, 65536))
        self.edges -= len(offsets)
        if tag == 33:
            _need(len(keys) == len(offsets))
        if not offsets:
            _need(pos == end)
            return ({} if tag == 33 else []), 1
        # The stored order may differ from the logical order, and offsets may
        # repeat. Parse each distinct span once. Bound the expanded graph too.
        order = sorted(set(offsets))
        _need(order[0] == 0 and order[-1] < end - pos)
        decoded = {}
        for a, b in zip(order, order[1:] + [end - pos]):
            decoded[a] = self.read(pos + a, pos + b, depth + 1)
        weight = 1 + sum(decoded[o][1] for o in offsets)
        if weight > _MAX_EXPANDED:
            raise FormatError('limit', 'PSB references exceed traversal budget')
        if tag == 33:
            return {self.names[k]: decoded[o][0] for k, o in zip(keys, offsets)}, weight
        return [decoded[o][0] for o in offsets], weight


def parse(raw):
    if type(raw) is not bytes or not _HEADER.size <= len(raw) <= _MAX_FILE:
        raise FormatError('limit', 'Expected bounded PSB bytes')
    magic, version, flags, size, names, table, data, chunks, lengths, payload, tree, check = _HEADER.unpack_from(raw)
    _need(magic == b'PSB\0' and version == 3 and flags == 0)
    _need(size == names == _HEADER.size and names < tree < table < data <= chunks
          and lengths == chunks + 3 and payload == lengths + 3 == len(raw))
    _need(raw[chunks:] == _EMPTY_RESOURCES and check == zlib.adler32(raw[8:40]))
    offsets, end = _array(raw, table, data, _MAX_STRINGS)
    _need(end == data and offsets and offsets[0] == 0)
    strings = []
    for a, b in zip(offsets, offsets[1:] + (chunks - data,)):
        _need(0 <= a < b <= chunks - data and b - a <= _MAX_TEXT + 1)
        part = raw[data + a:data + b]
        _need(part[-1] == 0 and b'\0' not in part[:-1])
        strings.append(_utf8(part[:-1]))
    values = tuple(strings)
    reader = _Tree(raw, _keys(raw, names, tree), values)
    root, _ = reader.read(tree, table)
    _need(type(root) is dict)
    return Parsed(root, values)


def rewrite(raw, changes):
    """Replace entire pool slots, preserving all reference IDs and tree bytes."""
    doc = parse(raw)
    if type(changes) is not dict or len(changes) > len(doc.strings):
        raise FormatError('text', 'Expected bounded PSB slot replacements')
    for key, text in changes.items():
        if type(key) is not int or not 0 <= key < len(doc.strings):
            raise FormatError('unknown_key', 'Unknown PSB string slot')
        if type(text) is not str or len(text) > _MAX_TEXT or '\0' in text:
            raise FormatError('text', 'Invalid PSB replacement')
    if all(doc.strings[k] == v for k, v in changes.items()):
        return raw
    return _assemble(raw, tuple(changes.get(i, v) for i, v in enumerate(doc.strings)))


def _encoded_array(values, raw, pos):
    count_width = max(raw[pos] - 12, (len(values).bit_length() + 7) // 8)
    item_width = max(raw[pos + 1 + raw[pos] - 12] - 12, (max(values).bit_length() + 7) // 8)
    result = bytearray([12 + count_width])
    result.extend(len(values).to_bytes(count_width, 'little'))
    result.append(12 + item_width)
    for value in values:
        result.extend(value.to_bytes(item_width, 'little'))
    return result


def _assemble(raw, strings, tree=None):
    old_table = struct.unpack_from('<I', raw, 16)[0]
    if tree is None:
        out = bytearray(raw[:old_table])
    else:
        out = bytearray(raw[:struct.unpack_from('<I', raw, 36)[0]])
        out.extend(tree)
    table = len(out)
    contents = bytearray()
    offsets = []
    for text in strings:
        offsets.append(len(contents))
        try:
            part = text.encode('utf-8')
        except UnicodeError:
            raise FormatError('encoding', 'PSB replacement must encode as UTF-8') from None
        if len(part) > _MAX_TEXT or table + len(contents) + len(part) + 1 > _MAX_FILE:
            raise FormatError('limit', 'PSB replacement exceeds the output budget')
        contents.extend(part)
        contents.append(0)
    out.extend(_encoded_array(offsets, raw, old_table))
    data = len(out)
    chunks = data + len(contents)
    if chunks + len(_EMPTY_RESOURCES) > _MAX_FILE:
        raise FormatError('limit', 'PSB document exceeds the output budget')
    out.extend(contents)
    out.extend(_EMPTY_RESOURCES)
    struct.pack_into('<5I', out, 16, table, data, chunks, chunks + 3, chunks + 6)
    struct.pack_into('<I', out, 40, zlib.adler32(out[8:40]))
    return bytes(out)


def _occurrences(value, counts):
    if isinstance(value, String):
        counts[value.index] += 1
    elif type(value) is list or type(value) is dict:
        for item in value if type(value) is list else value.values():
            _occurrences(item, counts)


def _split_plan(doc, changes):
    if type(changes) is not dict or len(changes) > 100000:
        raise FormatError('limit', 'Expected bounded PSB path replacements')
    groups = {}
    size = path_length = 0
    for path, target in changes.items():
        if type(path) is not tuple or not 1 <= len(path) <= 40:
            raise FormatError('unknown_key', 'Expected an exact PSB value path')
        path_length += len(path)
        if path_length > _MAX_EXPANDED:
            raise FormatError('limit', 'Too many PSB path components')
        value = doc.root
        for step in path:
            if type(value) is dict and type(step) is str and len(step) <= 256 and step in value:
                value = value[step]
            elif type(value) is list and type(step) is int and 0 <= step < len(value):
                value = value[step]
            else:
                raise FormatError('unknown_key', 'Unknown PSB value path')
        if type(value) is not String:
            raise FormatError('unknown_key', 'Only PSB strings are editable')
        if type(target) is not str or len(target) > _MAX_TEXT:
            raise FormatError('text', 'Invalid PSB replacement')
        size += len(target)
        if size > 4 * _MAX_FILE:
            raise FormatError('limit', 'Combined PSB path edits exceed budget')
        if '\0' in target:
            raise FormatError('text', 'PSB strings cannot contain NUL')
        if value != target:
            groups.setdefault(value.index, {}).setdefault(target, []).append(path)
    strings = list(doc.strings)
    updates = {}
    if groups:
        counts = [0] * len(strings)
        _occurrences(doc.root, counts)
        for slot in sorted(groups):
            targets = groups[slot]
            # Keep the old value whenever even one reference remains untouched.
            if sum(map(len, targets.values())) == counts[slot]:
                strings[slot] = min(targets)
            for value in sorted(targets):
                if value == strings[slot]:
                    continue
                if len(strings) >= _MAX_STRINGS:
                    raise FormatError('limit', 'PSB split slots exceed pool capacity')
                for path in targets[value]:
                    cursor = updates
                    for step in path[:-1]:
                        cursor = cursor.setdefault(step, {})
                    cursor[path[-1]] = len(strings)
                strings.append(value)
    return tuple(strings), updates


def _retarget(raw, node, edits, start, end):
    """Rebuild only ancestors of divergent references, retaining native order."""
    if type(node) is String:
        width = max(raw[start] - 20, (edits.bit_length() + 7) // 8)
        return bytes([20 + width]) + edits.to_bytes(width, 'little')
    table = start + 1
    if type(node) is dict:
        _, table = _array(raw, table, end, len(node))
    offsets, base = _array(raw, table, end, len(node))
    keys = list(node) if type(node) is dict else range(len(node))
    aliases = {}
    for i, offset in enumerate(offsets):
        aliases.setdefault(offset, []).append(i)
    order = sorted(aliases)
    new_offsets = [0] * len(node)
    body = bytearray()
    for a, b in zip(order, order[1:] + [end - base]):
        # Sharing is local to this one child span. Never coalesce unrelated
        # old nodes merely because they happen to have identical bytes.
        versions = {}
        saved = None
        for i in aliases[a]:
            key = keys[i]
            if key not in edits:
                if saved is None:
                    saved = len(body)
                    body.extend(raw[base + a:base + b])
                new_offsets[i] = saved
            else:
                changed = _retarget(raw, node[key], edits[key], base + a, base + b)
                if changed not in versions:
                    versions[changed] = len(body)
                    body.extend(changed)
                new_offsets[i] = versions[changed]
            if len(body) > _MAX_FILE:
                raise FormatError('limit', 'Split PSB subtrees exceed output budget')
    return raw[start:table] + bytes(_encoded_array(new_offsets, raw, table)) + bytes(body)


def _check_tree(before, after, edits):
    _need(type(before) is type(after))
    if type(before) is String:
        _need(after.index == (before.index if edits is None else edits))
    elif type(before) is list or type(before) is dict:
        _need(len(before) == len(after))
        if type(before) is dict:
            _need(tuple(before) == tuple(after))
        for key in before if type(before) is dict else range(len(before)):
            _check_tree(before[key], after[key], edits.get(key) if edits else None)
    else:
        _need(before == after)


def rewrite_paths(raw, changes):
    """Replace exact tree paths. Split aliased strings only when values diverge."""
    doc = parse(raw)
    strings, edits = _split_plan(doc, changes)
    if strings == doc.strings:
        return raw
    tree = None
    if edits:
        start = struct.unpack_from('<I', raw, 36)[0]
        end = struct.unpack_from('<I', raw, 16)[0]
        tree = _retarget(raw, doc.root, edits, start, end)
    output = _assemble(raw, strings, tree)
    fresh = parse(output)
    _need(fresh.strings == strings)
    _check_tree(doc.root, fresh.root, edits)
    return output
