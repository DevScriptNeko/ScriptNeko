# SPDX-License-Identifier: GPL-3.0-only
"""Root Double's exact Win32 caption slot, separate from its window class."""
from hashlib import sha256
from struct import error as StructError, pack_into, unpack_from

from plugins.vn_cri_iwaihime.launcher_resource_layout import string_block
from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive, checksum
from scriptneko.sdk import FormatError

SIZE = 1896448
PIN = 'f411fc0ae1e536b7388cd995f9a51cfb65a49ea0fb695a7affe5f0b1cb35dd34'
IMMUTABLE = '12380c2ddf733e48fa3b2551e4c9be576e75950ca5a640d6ff8465d0e23d65c9'
CLASS_PIN = '4038b1db37f880e7a4251685b52490a88b2b13523b4de23e6d145aa72886e57f'
WINDOW_CLASS = 13
WINDOW_TITLE = 7
TABLE = 1545512
LIMIT = 120
TABLE_SIZE_FIELD = 1239236
EXPECTED_ROWS = {WINDOW_CLASS, WINDOW_TITLE}


def decode(raw):
    if not 0 < len(raw) <= LIMIT:
        raise FormatError('size', 'The Windows string table exceeded its original resource slot')
    try:
        rows, canonical = string_block(raw)
    except (StructError, ValueError) as error:
        raise FormatError('resource', 'Invalid Root Double Windows string table') from error
    if rows.keys() != EXPECTED_ROWS or canonical != raw \
            or sha256(rows[WINDOW_CLASS].encode('utf-16le')).hexdigest() != CLASS_PIN:
        raise FormatError('resource', 'Unexpected Root Double Windows title and class table')
    return rows


def encode(raw, title):
    decode(raw)
    if not isinstance(title, str) or not title.strip() or not title.isprintable():
        raise FormatError('text', 'Enter a printable window title')
    try:
        _, rewritten = string_block(raw, ((WINDOW_TITLE, title),))
    except (StructError, ValueError) as error:
        raise FormatError('text', 'Enter a valid UTF-16 window title within its original space') from error
    if len(rewritten) > LIMIT:
        raise FormatError('size', 'The translated window title exceeds its original resource space')
    return rewritten


def icon_scopes(raw, state):
    for _, start, extent, kind in state.members:
        width, = unpack_from('<i', raw, start + 4)
        first, end = start + 40, start + 40 + 4 * width**2
        if kind != 3 or not 16 <= width <= 256 or end > start + extent:
            raise FormatError('geometry', 'The expected fixed-size Root Double icon changed')
        yield first, end


def fill(stock, icons, title):
    if len(stock) != SIZE or sha256(stock).hexdigest() != PIN or len(icons) != SIZE:
        raise FormatError('stock', 'Expected exact local Root Double Windows build 1035581')
    state = PEPictureArchive().parse(stock)
    checksum_span = (state.checksum_field, 4)
    spans = []
    for first, end in icon_scopes(stock, state):
        if stock[first + 3:end:4] != icons[first + 3:end:4]:
            raise FormatError('alpha', 'The native icon alpha must remain unchanged')
        spans.append((first, end - first))
    allowed = tuple(sorted((*spans, checksum_span)))
    output = bytearray(stock)
    for offset, count in allowed:
        output[offset:offset + count] = icons[offset:offset + count]
    if bytes(output) != icons:
        raise FormatError('resource', 'A change outside the validated icon planes was rejected')
    source = stock[TABLE:TABLE + LIMIT]
    replacement = encode(source, title)
    output[TABLE:TABLE + LIMIT] = replacement.ljust(LIMIT, b'\0')
    pack_into('<I', output, TABLE_SIZE_FIELD, len(replacement))
    pack_into('<I', output, state.checksum_field, checksum(output, state.checksum_field))
    return bytes(output), tuple(sorted((*allowed, (TABLE, LIMIT), (TABLE_SIZE_FIELD, 4))))


def native_table(raw):
    if len(raw) != SIZE:
        raise FormatError('stock', 'Unexpected Root Double Windows executable size')
    length, = unpack_from('<I', raw, TABLE_SIZE_FIELD)
    if not 0 < length <= LIMIT or any(raw[TABLE + length:TABLE + LIMIT]):
        raise FormatError('resource', 'Unexpected Windows string table capacity or padding')
    return raw[TABLE:TABLE + length]


def reopen(raw):
    return decode(native_table(raw))


def verify_resource_container(raw, state):
    table = native_table(raw)
    values = decode(table)
    if not values[WINDOW_TITLE].strip() or not values[WINDOW_TITLE].isprintable():
        raise FormatError('text', 'Expected a printable Root Double window title')
    checksum_span = (state.checksum_field, 4)
    native_checksum, = unpack_from('<I', raw, state.checksum_field)
    if native_checksum != checksum(raw, state.checksum_field):
        raise FormatError('checksum', 'Unexpected Root Double Windows checksum')
    constant = bytearray(raw)
    for start, end in icon_scopes(raw, state):
        pixels = (end - start) // 4
        for lane in range(3):
            constant[start + lane:end:4] = bytes(pixels)
    for offset, size in (checksum_span, (TABLE, LIMIT), (TABLE_SIZE_FIELD, 4)):
        constant[offset:offset + size] = bytes(size)
    if sha256(constant).hexdigest() != IMMUTABLE:
        raise FormatError('stock', 'Root Double Windows resources changed outside the qualified slots')
    return table
