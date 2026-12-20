"""Unwired compact DW_PACK writer for exactly contiguous, sub2GiB sources.

SPDX-License-Identifier: GPL-3.0-only
Native headers, names, archive part/ordinal fields and unknown metadata survive.
No gap, padding, alias or oversized native seek policy is inferred or relaxed.
"""
from hashlib import sha256

from plugins.vn_dwpack.archive import (directory, alias, PAYLOAD_FIELDS,
                                       HEADER, ROW)
from plugins.vn_dwpack.huffman import MAX_BYTES, compress, decompress
from scriptneko.sdk import GameAssetError
from .chunk_recompression import recompress as recompress_chunks

CHUNK = 4*1024**2
MAX_NATIVE_OUTPUT = 2**31-1


def fail(message):
    raise GameAssetError('compact-dwpack', message)


def read_exact(source, size):
    out = bytearray()
    for start in range(0, size, CHUNK):
        wanted = min(CHUNK, size-start)
        piece = source.read(wanted)
        if type(piece) is not bytes or len(piece) != wanted:
            fail('Native source ended early or returned a non-byte chunk')
        out.extend(piece)
    return bytes(out)


def write(output, body):
    for start in range(0, len(body), CHUNK):
        piece = body[start:start+CHUNK]
        if output.write(piece) != len(piece):
            fail('Native output write was incomplete')


def copy(source, output, size):
    for start in range(0, size, CHUNK):
        write(output, read_exact(source, min(CHUNK, size-start)))


def digest(source):
    source.seek(0)
    value = sha256()
    while piece := source.read(CHUNK):
        if type(piece) is not bytes:
            fail('Native SHA witness returned non-byte data')
        value.update(piece)
    return value.hexdigest()


def captured_member(source, slot):
    source.seek(slot.offset)
    raw = read_exact(source, slot.stored)
    return decompress(raw, slot.expanded) if slot.compressed else raw


class Capture:
    def __init__(self, source, slot):
        self.source, self.slot = source, slot
        self.active = True
        self.body = None

    def __call__(self):
        if not self.active:
            fail('Expired native member supplier')
        if self.body is None:
            self.body = captured_member(self.source, self.slot)
        return self.body

    def close(self):
        self.active = False
        self.body = None


def rebuild(source, output, transform, *, max_output=MAX_NATIVE_OUTPUT, check=None):
    """transform(slot, bounded_original_supplier) -> replacement bytes or None.

    One member is processed at a time. None preserves the native compressed body
    without recompression. A byte-equal replacement does the same after checking.
    Callback suppliers are operation-local; callers must not retain/reenter them.
    """
    if alias(source, output) or not callable(transform):
        fail('Native source/output must be distinct and transform callable')
    if type(max_output) is not int or not 1 <= max_output <= MAX_NATIVE_OUTPUT:
        fail('Native output must retain the conservative signed seek boundary')
    source_before = digest(source)
    source_size = source.seek(0, 2)
    if source_size > MAX_NATIVE_OUTPUT:
        fail('Source exceeds the independently scoped native seek boundary')
    source.seek(0)
    header = read_exact(source, HEADER.size)
    count = HEADER.unpack(header)[2]
    if not 1 <= count <= 8192:
        fail('Source exceeds the private qualified directory bound')
    slots, base, _ = directory(source)
    cursor = base
    for slot in slots:
        if slot.offset != cursor or slot.compressed != 1:
            fail('Opaque gap, padding, reordered or overlapping source members')
        cursor += slot.stored
    if cursor != source_size:
        fail('Opaque trailing source bytes')
    source.seek(0)
    prefix = read_exact(source, base)
    if base > max_output:
        fail('Native directory exceeds output budget')
    output.seek(0)
    output.truncate(0)
    write(output, prefix)
    position = base
    receipts = []
    for slot in slots:
        if check is not None:
            check()
        original = Capture(source, slot)
        try:
            replacement = transform(slot, original)
            if replacement is not None and type(replacement) is not bytes:
                fail('Native replacement must be exact bytes or None')
            changed = replacement is not None and replacement != original()
            prior_expanded = original() if changed else None
        finally:
            original.close()
        if changed:
            if not 1 <= len(replacement) <= MAX_BYTES:
                fail('Changed native member exceeds its bounded expanded extent')
            chunk_counts = None
            if len(replacement) == len(prior_expanded):
                source.seek(slot.offset)
                prior_packed = read_exact(source, slot.stored)
                encoded, chunk_counts = recompress_chunks(prior_packed, prior_expanded, replacement, check=check)
                del prior_packed
            else:
                encoded = compress(replacement)
            if len(encoded) > MAX_BYTES:
                fail('Changed native compressed member exceeds its byte budget')
            amount, expanded, compressed = len(encoded), len(replacement), slot.compressed
        else:
            amount, expanded, compressed = slot.stored, slot.expanded, slot.compressed
        if position+amount > max_output:
            fail('Compact native output would cross its conservative seek boundary')
        output.seek(position)
        if changed:
            write(output, encoded)
        else:
            source.seek(slot.offset)
            copy(source, output, slot.stored)
        output.seek(slot.record)
        write(output, PAYLOAD_FIELDS.pack(amount, expanded, compressed, position-base))
        receipts.append({'name': slot.name, 'changed': changed, 'stored_bytes': amount,
                         'expanded_bytes': expanded, 'relative_offset': position-base,
                         'chunk_recompression': chunk_counts if changed else None})
        position += amount
        replacement = None
        prior_expanded = None
        if changed:
            del encoded
    output.seek(position)
    output.truncate(position)
    if digest(source) != source_before:
        fail('Native physical source changed during the operation')
    output.seek(0)
    fresh, fresh_base, _ = directory(output)
    if fresh_base != base or [s.name for s in fresh] != [s.name for s in slots]:
        fail('Fresh compact native directory lost identities or order')
    output.seek(0)
    return {'source_sha256': source_before, 'source_bytes': source_size,
            'output_bytes': position, 'source_exactly_contiguous': True,
            'native_output_below_signed2GiB': True, 'members': receipts}
