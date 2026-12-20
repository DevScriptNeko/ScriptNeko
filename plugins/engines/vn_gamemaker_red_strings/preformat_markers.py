# SPDX-License-Identifier: GPL-3.0-only
"""Exact DS-map402 marker cells and inert native preformat character positions."""
from dataclasses import dataclass
import math
import re
from struct import unpack_from, pack_into
from .preformat_literals import native_text, fail

MAX_BYTES = 512 * 1024
INI = re.compile(rb'\[MARKERS\]\r?\nmk="([0-9A-F]*)"(?:\r?\n)?\Z')
MARKER = re.compile(r'\[SETMARKER:([^\[\]]+)\]')


@dataclass(frozen=True)
class Cell:
    name: str
    value_offset: int
    position: int


@dataclass(frozen=True)
class MarkerMap:
    prefix: bytes
    suffix: bytes
    payload: bytes
    cells: tuple


def parse(raw):
    if type(raw) is not bytes or not 20 <= len(raw) <= MAX_BYTES:
        fail('limit', 'Expected a bounded literal native marker map')
    match = INI.fullmatch(raw)
    if match is None:
        fail('variant', 'Only the reviewed native uppercase-hex marker INI is admitted')
    try:
        payload = bytes.fromhex(match[1].decode('ascii'))
    except ValueError as error:
        fail('encoding', 'Native marker map contains invalid hexadecimal bytes')
    if not 8 <= len(payload) <= 256 * 1024:
        fail('limit', 'Native marker map payload exceeds its bound')
    version, count = unpack_from('<II', payload)
    if version != 402 or count > 4096:
        fail('variant', 'Only DS-map402 string-key/real-value cells are admitted')
    cells, names, at = [], set(), 8
    for _ in range(count):
        if at + 8 > len(payload):
            fail('bounds', 'Truncated native marker key header')
        key_type, size = unpack_from('<II', payload, at)
        at += 8
        if key_type != 1 or not 0 < size <= 512 or at + size + 12 > len(payload):
            fail('variant', 'Unknown native marker key type or extent')
        try:
            name = payload[at:at + size].decode('utf8', 'strict')
        except UnicodeError as error:
            fail('encoding', 'Native marker names must be UTF-8')
        if name in names or any(c in '[]\r\n\0' for c in name):
            fail('metadata', 'Invalid or duplicated native marker name')
        names.add(name)
        at += size
        value_type, position = unpack_from('<Id', payload, at)
        if value_type != 0 or not math.isfinite(position) or not 1 <= position <= 2**24 or int(position) != position:
            fail('variant', 'Unknown native marker position representation')
        cells.append(Cell(name, at + 4, int(position)))
        at += 12
    if at != len(payload):
        fail('variant', 'Unknown trailing native marker map bytes')
    return MarkerMap(raw[:match.start(1)], raw[match.end(1):], payload, tuple(cells))


def positions(preformat):
    # This is the proved loader text view, not command execution. Native map
    # writes replace repeated keys, so the final SETMARKER occurrence wins.
    view = ''.join(line.partition('//')[0] for line in re.split(r'\r\n|\n|\r', native_text(preformat)))
    return {m[1]: m.start() + 1 for m in MARKER.finditer(view)}


def verify(preformat, markers):
    expected = positions(preformat)
    if expected != {cell.name: cell.position for cell in markers.cells}:
        fail('metadata', 'Native marker cells do not match the paired text positions')


def relocate(original_preformat, updated_preformat, raw_markers):
    markers = parse(raw_markers)
    verify(original_preformat, markers)
    new = positions(updated_preformat)
    if set(new) != {cell.name for cell in markers.cells}:
        fail('metadata', 'Native edits changed marker names')
    payload = bytearray(markers.payload)
    for cell in markers.cells:
        value = new[cell.name]
        if not 1 <= value <= 2**24:
            fail('limit', 'Relocated native marker exceeds its real-integer bound')
        pack_into('<d', payload, cell.value_offset, value)
    output = markers.prefix + payload.hex().upper().encode('ascii') + markers.suffix
    fresh = parse(output)
    verify(updated_preformat, fresh)
    return output
