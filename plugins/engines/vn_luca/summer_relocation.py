# SPDX-License-Identifier: GPL-3.0-only
"""Experimental relocation of explicitly verified Steam 1.4.2.1 scenario references."""
from collections import defaultdict
from io import BytesIO
from struct import pack, pack_into
import re

from .archive import LucaPakCodec
from .cz import CzImageCodec
from .loopers_dialogue import records
from .loopers_story import bookmarks
from .script import _read_string
from .voice_dialogue import cross_calls
from .summer_story import ARCHIVE, SPECIAL, U32


LOCAL = {15, 17, 18, 19}
BOOKMARK = re.compile(rb'([^\r\n,:()]{0,512}):([0-9]{1,9})\(([0-9]{1,9})\),')


def traverse(raw):
    rows = records(raw)
    offsets = {row.offset: order for order, row in enumerate(rows)}
    local, external = {}, {}
    for ordinal, row in enumerate(rows):
        if row.opcode == 16:
            raise ValueError('Unqualified native ONGOTO command')
        if row.opcode not in LOCAL:
            continue
        position = row.params + (2 if row.opcode == 17 else 0)
        if row.opcode in (18, 19):
            position, _ = _read_string(raw, row.params, row.stop, 'utf-8', 'expression')
        if position + 4 != row.stop:
            raise ValueError('Unqualified native branch width')
        target, = U32.unpack_from(raw, position)
        if target not in offsets:
            raise ValueError('Native jump misses a scenario record boundary')
        local[ordinal] = (position, offsets[target])
    call_ordinals = [order for order, row in enumerate(rows) if row.opcode in (21, 22)]
    for ordinal, entry in zip(call_ordinals, cross_calls(raw, rows), strict=True):
        external[ordinal] = entry
    return rows, offsets, local, external


def project_source(raw, scene, address_book):
    """Represent linked record destinations by stable ordinal inside workspace bytes."""
    _rows, _offsets, local, external = scene
    projected = bytearray(raw)
    for address, target in local.values():
        pack_into('<I', projected, address, target)
    for address, peer, target in external.values():
        ordinal = address_book[peer][target]
        if address is not None:
            pack_into('<I', projected, address, ordinal)
        elif ordinal != 0:
            raise ValueError('Implicit jump must enter the target scenario at its start')
    return bytes(projected)


def bookmark_relocation(lines, addresses):
    result, count, empty = [], 0, 0
    for scene_id, old in enumerate(lines):
        start = 0
        parts = []
        for field in BOOKMARK.finditer(old):
            if field.start() != start or scene_id not in addresses:
                raise ValueError('Unqualified native bookmark shape')
            if not field[1]:
                if scene_id != 116 or empty:
                    raise ValueError('Unqualified empty native bookmark name')
                empty += 1
            position = int(field[2])
            target = addresses[scene_id][position]
            a, b = field.span(2)
            replacement = field[2] if position == target else str(target).encode('ascii')
            parts.extend((old[start:a], replacement, old[b:field.end()]))
            start = field.end()
            count += 1
        if start != len(old):
            raise ValueError('Unqualified trailing native bookmark format')
        result.append(b''.join(parts))
    if (len(lines), count, empty) != (419, 1474, 1):
        raise ValueError('Source bookmark count differs from the exact native edition')
    return result


def build_records(raw, rows, alterations):
    output, coords = [], []
    cursor = 0
    for ordinal, row in enumerate(rows):
        following = rows[ordinal + 1].offset if ordinal + 1 < len(rows) else len(raw)
        if ordinal in alterations:
            start, end, content = alterations[ordinal]
            if not row.params <= start <= end <= row.stop or row.opcode not in (29, 36, 40, 43, 126):
                raise ValueError('Edited field lies outside its original text record')
            length = row.stop - row.offset + len(content) - (end - start)
            if not 4 <= length <= 65535:
                raise ValueError('Edited text record exceeds native byte extent')
            # Preserve the original alignment byte when the original record
            # had one. A newly odd record uses the witnessed ordinary zero.
            pad = (raw[row.stop:following] or b'\0') if length & 1 else b''
            value = pack('<H', length) + raw[row.offset + 2:start] + content + raw[end:row.stop] + pad
        else:
            value = raw[row.offset:following]
        coords.append(cursor)
        cursor += len(value)
        output.append(value)
    return bytearray(b''.join(output)), coords


def rebuild(source, target, changes):
    """Changes map source member key to record ordinal/replacement span triples."""
    archive = LucaPakCodec()
    index = archive.inspect(source, ARCHIVE)
    scenes, lines, marker = {}, None, None
    for member in index.members:
        raw = archive._read(source, member.state.offset, member.size)
        if member.name == '_scr_label':
            lines, marker = bookmarks(raw), member
        if member.name not in SPECIAL:
            rows, by_offset, local, external = traverse(raw)
            scenes[member.name] = (member, raw, rows, by_offset, local, external)
    if len(scenes) != 421 or len(index.members) != 427 or lines is None:
        raise ValueError('Unqualified installed SCRIPT members')
    native_keys = {row[0].key for row in scenes.values()}
    if set(changes) - native_keys:
        raise ValueError('Unknown edited native scenario')

    generated, coordinates, affected = {}, {}, defaultdict(int)
    for name, (member, raw, rows, _by_offset, _local, _external) in scenes.items():
        if member.key in changes:
            new, positions = build_records(raw, rows, changes[member.key])
            generated[name] = new
            coordinates[name] = positions
        else:
            coordinates[name] = [row.offset for row in rows]
    for name, (member, raw, rows, _by_offset, local, external) in scenes.items():
        current = generated.get(name)
        coords = coordinates[name]
        for ordinal, (address, target_ordinal) in local.items():
            new = coords[target_ordinal]
            if new != rows[target_ordinal].offset:
                if current is None:
                    current = generated[name] = bytearray(raw)
                offset = coords[ordinal] + address - rows[ordinal].offset
                pack_into('<I', current, offset, new)
                affected['local'] += 1
        for ordinal, (address, peer, old) in external.items():
            peer_offset = scenes[peer][3][old]
            new = coordinates[peer][peer_offset]
            if address is None:
                if old != new:
                    raise ValueError('Non-explicit native jump target shifted unexpectedly')
                continue
            if old != new:
                if current is None:
                    current = generated[name] = bytearray(raw)
                offset = coords[ordinal] + address - rows[ordinal].offset
                pack_into('<I', current, offset, new)
                affected['external'] += 1

    native = {scenes[name][0].key: BytesIO(raw) for name, raw in generated.items() if raw != scenes[name][1]}
    addresses = {member.state.native_id: dict(zip(by_offset, coordinates[name], strict=True))
                 for name, (member, _raw, _rows, by_offset, _local, _external) in scenes.items()}
    converted = bookmark_relocation(lines, addresses)
    if converted != lines:
        decoded = b'\r\n'.join(converted)
        encoded = b'LZW\0' + U32.pack(len(decoded)) + CzImageCodec()._pack(decoded)
        native[marker.key] = BytesIO(encoded)
        affected['bookmark_rows'] = sum(a != b for a, b in zip(lines, converted, strict=True))
    archive.rebuild(source, index, native, target, ARCHIVE)
    return dict(affected)
