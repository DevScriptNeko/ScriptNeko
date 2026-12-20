# SPDX-License-Identifier: GPL-3.0-only
"""Private GM15 STRG append primitive, without rewriting CODE or old strings.

Selection is supplied by a separately reviewed display-sink scope. This module
does not decide that a string is prose merely because it looks human-readable.
"""
from hashlib import sha256
from io import BytesIO
import struct
from .growing_archive import GrowingArchive8, VARIANT, MAX_FILE
from .prefix_wire import require

MAX_STRINGS = 100000
MAX_LITERAL = 1024 * 1024


def strings(raw, index):
    chunks = index.state.chunks
    require(tuple(c[0] for c in chunks[-3:]) == ('STRG', 'TXTR', 'AUDO'),
            'variant', 'Reviewed STRG relocation requires exact final STRG/TXTR/AUDO order')
    chunk = chunks[-3]; start, end = chunk[2:]
    require(start + 4 <= end, 'bounds', 'Native STRG count is truncated')
    count, = struct.unpack_from('<I', raw, start)
    require(count <= MAX_STRINGS and start + 4 + count * 4 <= end, 'bounds', 'Native STRG count exceeds its chunk')
    pointers = struct.unpack_from('<' + 'I' * count, raw, start + 4)
    table_end = start + 4 + count * 4; records = []
    for pointer in pointers:
        require(table_end <= pointer <= end - 5, 'bounds', 'Native STRG record exceeds its chunk')
        length, = struct.unpack_from('<I', raw, pointer)
        require(length <= MAX_LITERAL and pointer + 5 + length <= end and raw[pointer + 4 + length] == 0,
                'bounds', 'Native STRG payload extent or terminator is invalid')
        value = raw[pointer + 4:pointer + 4 + length]
        try:
            text = value.decode('utf8', 'strict')
        except UnicodeError:
            require(False, 'encoding', 'Native STRG is not strict UTF-8')
        require('\0' not in text, 'variant', 'Native STRG contains an embedded NUL')
        records.append((pointer, value))
    return tuple(records)


def rebuild(raw, changes, *, selected_ids, cancellation=None):
    """Append selected UTF8 values and rebase only final TXTR/AUDO pointers.

    Returns immutable native bytes. All selected and unselected strings, every
    atlas hash and the old string/CODE bytes are independently checked below.
    The public archive wrapper remains responsible for source-stream leases.
    """
    require(type(raw) is bytes and len(raw) <= MAX_FILE, 'limit', 'Native FORM exceeds512MiB')
    require(type(selected_ids) is tuple and all(type(i) is int and i >= 0 for i in selected_ids)
            and len(set(selected_ids)) == len(selected_ids) and len(selected_ids) <= 512,
            'config', 'Expected a bounded reviewed display-string selection')
    require(type(changes) is dict and all(type(i) is int and i in selected_ids and type(v) is bytes for i, v in changes.items()),
            'mapping', 'Only reviewed native STRG identities may be replaced')
    codec = GrowingArchive8(check=cancellation) if cancellation is not None else GrowingArchive8()
    index = codec.inspect(BytesIO(raw), {'variant': VARIANT}); original = strings(raw, index)
    require(all(i < len(original) for i in selected_ids), 'bounds', 'Reviewed native string identity is absent')
    effective = {}
    for identity, value in changes.items():
        require(len(value) <= MAX_LITERAL and b'\0' not in value, 'limit', 'Edited native STRG value exceeds its literal budget')
        try:
            value.decode('utf8', 'strict')
        except UnicodeError:
            require(False, 'encoding', 'Edited native STRG must be strict UTF-8')
        if value != original[identity][1]:
            effective[identity] = value
    if not effective:
        return raw
    strg, txtr, audio = index.state.chunks[-3:]
    prefix = bytearray(raw[:txtr[1]]); appended = bytearray()
    for identity, value in sorted(effective.items()):
        appended.extend(bytes((-(txtr[1] + len(appended))) % 4))
        pointer = txtr[1] + len(appended)
        appended.extend(struct.pack('<I', len(value)) + value + b'\0')
        struct.pack_into('<I', prefix, strg[2] + 4 + identity * 4, pointer)
    appended.extend(bytes((-len(appended)) % 128)); delta = len(appended)
    require(len(raw) + delta <= MAX_FILE, 'limit', 'Edited native FORM exceeds512MiB')
    texture_chunk = bytearray(raw[txtr[1]:audio[1]])
    texture_count, = struct.unpack_from('<I', texture_chunk, 8)
    for ordinal in range(texture_count):
        cell = 12 + ordinal * 4
        descriptor, = struct.unpack_from('<I', texture_chunk, cell)
        struct.pack_into('<I', texture_chunk, cell, descriptor + delta)
        local_pointer = descriptor - txtr[1] + 4
        image, = struct.unpack_from('<I', texture_chunk, local_pointer)
        struct.pack_into('<I', texture_chunk, local_pointer, image + delta)
    audio_chunk = bytearray(raw[audio[1]:]); audio_count, = struct.unpack_from('<I', audio_chunk, 8)
    for ordinal in range(audio_count):
        cell = 12 + ordinal * 4; pointer, = struct.unpack_from('<I', audio_chunk, cell)
        struct.pack_into('<I', audio_chunk, cell, pointer + delta)
    struct.pack_into('<I', prefix, strg[1] + 4, strg[3] - strg[2] + delta)
    struct.pack_into('<I', prefix, 4, len(raw) + delta - 8)
    result = bytes(prefix + appended + texture_chunk + audio_chunk)
    fresh = codec.inspect(BytesIO(result), {'variant': VARIANT}); after = strings(result, fresh)
    require(tuple(v for _, v in after) == tuple(effective.get(i, v) for i, (_, v) in enumerate(original)),
            'string', 'Fresh native STRG values differ from the requested values')
    require(tuple((m.key, m.name, m.state.digest) for m in fresh.members)
            == tuple((m.key, m.name, m.state.digest) for m in index.members),
            'image', 'STRG relocation changed native atlas identities or bytes')
    # Old UTF8 bodies and every metadata/CODE pointer still reference exactly
    # the original bytes. Only the selected counted STRG indirection cells move.
    before = bytearray(raw[:txtr[1]]); compare = bytearray(result[:txtr[1]])
    ranges = [(4, 8), (strg[1] + 4, strg[1] + 8)] + [(strg[2] + 4 + i * 4, strg[2] + 8 + i * 4) for i in effective]
    for start, end in ranges:
        before[start:end] = compare[start:end] = bytes(end - start)
    require(before == compare, 'metadata', 'STRG relocation changed original code or string bodies')
    # Full AUDO payload/gap bytes are untouched outside counted pointer cells.
    original_audio = bytearray(raw[audio[1]:]); new_audio = bytearray(result[fresh.state.chunks[-1][1]:])
    for ordinal in range(audio_count):
        at = 12 + ordinal * 4; original_audio[at:at + 4] = new_audio[at:at + 4] = bytes(4)
    require(original_audio == new_audio, 'audio', 'STRG relocation changed opaque audio bytes')
    return result
