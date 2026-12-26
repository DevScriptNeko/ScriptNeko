# SPDX-License-Identifier: GPL-3.0-only
"""Advisory character coverage of loose OpenType files, never a rendering test.

Read only the directory and selected metadata. No font registration, outline
decoding, hint execution or inference of which font the engine actually uses.
See https://learn.microsoft.com/en-us/typography/opentype/spec/cmap
"""

from struct import error as StructError, iter_unpack, unpack_from

from scriptneko.game_library.paths import GameLibraryPathError, file_identity, open_readonly


_MAX_FONTS = 32
_MAX_FILE = 64 * 1024**2
_MAX_CMAP = 1024**2
_MAX_SAMPLE = 128
# Choose a single Unicode map. Combining partial maps would overstate coverage.
_MAPS = ((3, 10, 12), (0, 4, 12), (0, 6, 12), (3, 1, 4), (0, 3, 4))


class _Unsupported(Exception):
    pass


def _require(valid):
    if not valid:
        raise _Unsupported


def _read(stream, offset, length):
    stream.seek(offset)
    block = stream.read(length)
    _require(len(block) == length)
    return block


def _metadata(stream):
    identity = file_identity(stream)
    size = identity['size']
    _require(12 <= size <= _MAX_FILE)
    flavor, count = unpack_from('>4sH', _read(stream, 0, 12))
    _require(flavor in (b'\0\1\0\0', b'OTTO') and 3 <= count <= 256)
    tables, intervals = {}, []
    for tag, _, offset, length in iter_unpack('>4sIII', _read(stream, 12, 16 * count)):
        _require(tag not in tables and 12 + count * 16 <= offset <= offset + length <= size)
        tables[tag] = (offset, length)
        if length:
            intervals.append((offset, offset + length))
    intervals.sort()
    _require(all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:])))
    head, head_size = tables.get(b'head', (0, 0))
    maxp, maxp_size = tables.get(b'maxp', (0, 0))
    cmap, cmap_size = tables.get(b'cmap', (0, 0))
    _require(head_size >= 54 and maxp_size >= 6 and 4 <= cmap_size <= _MAX_CMAP)
    _require(_read(stream, head + 12, 4) == b'\x5f\x0f\x3c\xf5')
    version, glyphs = unpack_from('>IH', _read(stream, maxp, 6))
    _require(glyphs and ((flavor == b'OTTO' and version == 0x5000)
                         or (flavor != b'OTTO' and version == 0x10000 and maxp_size >= 32)))
    raw = _read(stream, cmap, cmap_size)
    _require(file_identity(stream) == identity)
    return raw, glyphs


def _subtable(raw):
    version, count = unpack_from('>HH', raw)
    _require(version == 0 and 1 <= count <= 64 and 4 + 8 * count <= len(raw))
    offsets = {}
    for platform, encoding, offset in iter_unpack('>HHI', raw[4:4 + 8 * count]):
        _require(4 + 8 * count <= offset <= len(raw) - 2)
        form, = unpack_from('>H', raw, offset)
        key = platform, encoding, form
        if key in _MAPS:
            _require(key not in offsets)
            offsets[key] = offset
    for key in _MAPS:
        if key in offsets:
            return key[2], memoryview(raw)[offsets[key]:]
    raise _Unsupported


def _format12(raw, glyphs, codes):
    reserved, length, _, count = unpack_from('>HIII', raw, 2)
    _require(reserved == 0 and 0 < count <= 65535 and 16 + count * 12 == length <= len(raw))
    previous, hits, missing = -1, 0, False
    for first, last, base in iter_unpack('>III', raw[16:length]):
        _require(previous < first <= last <= 0x10ffff and base + last - first < glyphs)
        previous = last
        while hits < len(codes) and first <= codes[hits] <= last:
            missing |= base + codes[hits] - first == 0
            hits += 1
    return not missing and hits == len(codes)


def _format4(raw, glyphs, codes):
    length, _, twice = unpack_from('>HHH', raw, 2)
    _require(twice > 0 and not twice % 2 and 16 + 4 * twice <= length <= len(raw))
    starts = 16 + twice
    deltas = starts + twice
    ranges = deltas + twice
    previous, hits, missing = -1, 0, False
    for index in range(0, twice, 2):
        last, = unpack_from('>H', raw, 14 + index)
        first, = unpack_from('>H', raw, starts + index)
        _require(previous < first <= last)
        previous = last
        delta, = unpack_from('>h', raw, deltas + index)
        field = ranges + index
        offset, = unpack_from('>H', raw, field)
        if offset:
            _require(offset % 2 == 0 and field + offset >= ranges + twice
                     and field + offset + 2 * (last - first + 1) <= length)
        while hits < len(codes) and first <= codes[hits] <= last:
            code = codes[hits]
            if offset:
                value, = unpack_from('>H', raw, field + offset + 2 * (code - first))
                glyph = (value + delta) & 0xffff if value else 0
            else:
                glyph = (code + delta) & 0xffff
            _require(glyph < glyphs)
            missing |= glyph == 0
            hits += 1
    _require(first == previous == 0xffff)
    return not missing and hits == len(codes)


def inspect_fonts(root, paths, sample, check):
    """Count loose names, supported Unicode maps and maps covering the whole sample."""
    found = checked = covered = 0
    codes = sorted(set(map(ord, sample))) if sample and len(sample) <= _MAX_SAMPLE else []
    for index, (key, path) in enumerate(paths.items()):
        if index % 256 == 0:
            check()
        if not key.endswith(('.ttf', '.otf')):
            continue
        found += 1
        if found > _MAX_FONTS or not codes:
            continue
        check()
        try:
            with open_readonly(root, path) as stream:
                raw, glyphs = _metadata(stream)
            form, table = _subtable(raw)
            covers = (_format12 if form == 12 else _format4)(table, glyphs, codes)
        except (OSError, GameLibraryPathError, StructError, _Unsupported):
            # Unreadable and unsupported maps give no verdict about missing glyphs.
            continue
        checked += 1
        covered += int(covers)
    check()
    return dict(found=found, checked=checked, covered=covered)
