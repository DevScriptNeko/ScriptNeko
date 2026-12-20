"""BIFF8 cell patches retain formula tokens, XF records and other OLE streams.

Cached values use the independent BIFF8 reader. Original records are retained,
with positional indexes fixed
after new SST strings and cell records are inserted. CFB growth is append-only.
"""

from dataclasses import dataclass
import io
import math
import struct

from .contracts import FormatError
from .spreadsheet import Workbook, MAX_CELLS
from .biff8_reader import read_worksheets, SstCursor as _SstCursor

BOF, EOF, SST, CONTINUE, EXTSST = 0x0809, 0x000A, 0x00FC, 0x003C, 0x00FF
BOUND, INDEX, DBCELL, ROW, DIMENSION = 0x0085, 0x020B, 0x00D7, 0x0208, 0x0200
LABELSST, FORMULA, MULBLANK, MULRK = 0x00FD, 0x0006, 0x00BE, 0x00BD
SINGLE_CELLS = {LABELSST, FORMULA, 0x0201, 0x0203, 0x0204, 0x0205, 0x027E, 0x00D6}
MAX_RECORD = 8224


@dataclass
class Record:
    origin: int
    kind: int
    body: bytes

    def packed(self):
        return struct.pack("<HH", self.kind, len(self.body)) + self.body


def _u16(value, offset=0):
    return struct.unpack_from("<H", value, offset)[0]


def _u32(value, offset=0):
    return struct.unpack_from("<I", value, offset)[0]


def _records(stream):
    records, position, count = [], 0, 0
    while position + 4 <= len(stream):
        kind, size = struct.unpack_from("<HH", stream, position)
        if kind == 0 and size == 0 and not stream[position:].strip(b"\0"):
            break
        if size > MAX_RECORD or position + size + 4 > len(stream):
            raise FormatError("workbook", "Truncated or oversized BIFF record", str(position))
        body = stream[position + 4:position + size + 4]
        if kind == 0x002F:
            raise FormatError("encrypted_workbook", "Encrypted XLS files are not supported")
        if kind in SINGLE_CELLS:
            if len(body) < 6:
                raise FormatError("workbook", "Truncated BIFF cell record")
            count += 1
        elif kind in (MULBLANK, MULRK):
            width = 2 if kind == MULBLANK else 6
            if len(body) < 6 or (len(body) - 6) % width:
                raise FormatError("workbook", "Invalid BIFF multiple-cell record")
            count += (len(body) - 6) // width
        if count > MAX_CELLS:
            raise FormatError("limit", "Workbook data exceeds 1000000 cells")
        records.append(Record(position, kind, body))
        if len(records) > 1200000:
            raise FormatError("limit", "Workbook BIFF record count exceeds supported limits")
        position += size + 4
    if stream[position:].strip(b"\0"):
        raise FormatError("workbook", "Truncated BIFF record header", str(position))
    if not records or records[0].kind != BOF or len(records[0].body) < 4 or _u16(records[0].body) != 0x0600:
        raise FormatError("workbook_version", "XLS must use the Excel 97–2003 BIFF8 format")
    return records


def _sheet_offsets(records):
    starts, depth, globals_end = {}, 0, None
    for item in records:
        if item.kind == BOF:
            if len(item.body) < 4 or _u16(item.body) != 0x0600:
                raise FormatError("workbook_version", "Invalid BIFF8 substream BOF")
            if depth == 0:
                starts[item.origin] = item
            depth += 1
        elif item.kind == EOF:
            if not depth or item.body:
                raise FormatError("workbook", "Unbalanced BIFF substream EOF")
            depth -= 1
            if depth == 0 and globals_end is None:
                globals_end = item.origin
        elif depth == 0:
            raise FormatError("workbook", "BIFF record occurs outside a substream")
    if depth:
        raise FormatError("workbook", "Unterminated BIFF substream")
    sheets = {}
    used_offsets, used_names = set(), set()
    for record in records:
        if record.kind != BOUND:
            continue
        if len(record.body) < 8 or globals_end is None or record.origin > globals_end:
            raise FormatError("workbook", "Invalid BIFF sheet directory")
        offset = _u32(record.body)
        start = starts.get(offset)
        if start is None or offset <= globals_end or offset in used_offsets:
            raise FormatError("workbook", "Sheet directory does not point to a BIFF BOF")
        length, options = record.body[6], record.body[7]
        if not 1 <= length <= 31 or options & ~1 or len(record.body) != 8 + length * (2 if options & 1 else 1):
            raise FormatError("workbook", "Invalid BIFF sheet name length or encoding")
        try:
            name = record.body[8:8 + length * (2 if options & 1 else 1)].decode("utf-16-le" if options & 1 else "latin-1")
        except UnicodeError as exc:
            raise FormatError("workbook", "Invalid BIFF sheet name") from exc
        if name.casefold() in used_names:
            raise FormatError("workbook", "Workbook sheet names must be nonempty and unique")
        sheets[name] = offset
        used_offsets.add(offset)
        used_names.add(name.casefold())
    return sheets


def _ole(raw):
    import olefile
    try:
        return olefile.OleFileIO(io.BytesIO(raw), raise_defects=olefile.DEFECT_INCORRECT)
    except (OSError, ValueError, IndexError, struct.error) as exc:
        raise FormatError("workbook", "Malformed XLS compound-file container") from exc


def _stream(ole):
    name = next((name for name in ("Workbook", "Book") if ole.exists(name)), None)
    if name is None or ole.get_size(name) > 64 * 1024 * 1024:
        raise FormatError("workbook", "XLS package has no bounded workbook stream")
    try:
        return name, ole.openstream(name).read()
    except (OSError, ValueError, IndexError) as exc:
        raise FormatError("workbook", "Malformed XLS workbook stream") from exc


def load_xls(raw):
    with _ole(raw) as ole:
        stream_name, stream = _stream(ole)
    records = _records(stream)
    offsets = _sheet_offsets(records)
    try:
        sheets, defaults = read_worksheets(records, offsets)
    except FormatError:
        raise
    except (ValueError, IndexError, UnicodeError, struct.error) as exc:
        raise FormatError("workbook", "Malformed BIFF8 workbook") from exc
    return Workbook(sheets, {"stream_name": stream_name, "records": records,
                             "offsets": offsets, "defaults": defaults})


def _new_strings(values, *, first_capacity=MAX_RECORD):
    records, locations = [], []
    for value in values:
        encoded = value.encode("utf-16-le")
        count = len(encoded) // 2
        locations.append((len(records), 4))
        prefix = struct.pack("<HB", count, 1)
        first = True
        while first or encoded:
            capacity = first_capacity if not records else MAX_RECORD
            size = (capacity - len(prefix)) // 2 * 2
            # Keep each surrogate pair together for spreadsheet-reader compatibility.
            take = min(size, len(encoded))
            if take < len(encoded) and take >= 2 and 0xD800 <= _u16(encoded, take - 2) <= 0xDBFF:
                take -= 2
            records.append(Record(-1, CONTINUE, prefix + encoded[:take]))
            encoded = encoded[take:]
            prefix, first = b"\x01", False
    return records, locations


def _cell_records(record):
    if record.kind in SINGLE_CELLS:
        return [(record.body[:6], record.kind, record.body[6:])]
    if record.kind in (MULBLANK, MULRK):
        row, column = _u16(record.body), _u16(record.body, 2)
        width = 2 if record.kind == MULBLANK else 6
        count = (len(record.body) - 6) // width
        if _u16(record.body, len(record.body) - 2) != column + count - 1:
            raise FormatError("workbook", "BIFF multiple-cell column range is inconsistent")
        result = []
        for index in range(count):
            start = 4 + index * width
            result.append((struct.pack("<HH", row, column + index) + record.body[start:start + 2],
                           0x0201 if record.kind == MULBLANK else 0x027E,
                           record.body[start + 2:start + width]))
        return result
    return []


def _patch_cells(records, selected, end, changes, defaults):
    """Insert missing columns into their existing row block, preserving XF IDs."""
    output, remaining = [], {}
    for (row, column), index in changes.items():
        remaining.setdefault(row - 1, {})[column] = index
    pending_rows = {row - 1 for row, _ in changes}
    depth = 0
    selected_records = []
    for item in records:
        if selected <= item.origin < end:
            if item.kind == BOF:
                depth += 1
            elif item.kind == EOF:
                depth -= 1
            if depth == 1 and item.kind in SINGLE_CELLS | {MULBLANK, MULRK}:
                selected_records.append(item)
    last_for_row = {}
    for item in selected_records:
        last_for_row[_u16(item.body)] = item.origin
    selected_origins = {item.origin for item in selected_records}
    deferred = {}
    indexes = {item.origin: index for index, item in enumerate(records)}
    removed_continuations = set()
    for item in selected_records:
        if item.kind == 0x0204 and (_u16(item.body) + 1, _u16(item.body, 2)) in changes:
            index = indexes[item.origin] + 1
            while index < len(records) and records[index].kind == CONTINUE:
                removed_continuations.add(records[index].origin)
                index += 1
    extras = {0x0207, 0x0221, 0x04BC, 0x0236, CONTINUE}
    for row, origin in last_for_row.items():
        index = indexes[origin]
        if records[index].kind == FORMULA:
            while index + 1 < len(records) and records[index + 1].kind in extras:
                index += 1
            if records[index].origin != origin:
                deferred[records[index].origin] = row
    deferred_rows = set(deferred.values())
    def insert_pending(row, destination):
        pending = remaining.get(row, {})
        for target in sorted(pending):
            xf = defaults["rows"].get(row, defaults["columns"].get(target, defaults.get("fallback", 15)))
            destination.append(Record(-1, LABELSST, struct.pack("<HHHI", row, target, xf, pending.pop(target))))
    if not pending_rows <= set(last_for_row):
        raise FormatError("workbook", "Translation source row has no BIFF cell block")
    for record in records:
        if record.origin in removed_continuations:
            continue
        if record.origin not in selected_origins:
            output.append(record)
            if record.origin in deferred:
                insert_pending(deferred[record.origin], output)
            continue
        parts = _cell_records(record)
        replacement = []
        for prefix, kind, tail in parts:
            row, column = _u16(prefix), _u16(prefix, 2)
            pending = remaining.get(row, {})
            for target in sorted(key for key in pending if key < column):
                xf = defaults["rows"].get(row, defaults["columns"].get(target, defaults.get("fallback", 15)))
                replacement.append(Record(-1, LABELSST, struct.pack("<HHHI", row, target, xf, pending.pop(target))))
            if column in pending:
                if kind == FORMULA:
                    raise FormatError("formula_target", "A translation cannot replace a formula cell")
                replacement.append(Record(-1, LABELSST, prefix + struct.pack("<I", pending.pop(column))))
            else:
                replacement.append(Record(-1, kind, prefix + tail))
        if last_for_row[_u16(record.body)] == record.origin and _u16(record.body) not in deferred_rows:
            row = _u16(record.body)
            insert_pending(row, replacement)
        # Keep original multi-cell records byte-identical when there is no patch.
        if len(replacement) == len(parts) and all(part.body == prefix + tail and part.kind == kind
                                                 for part, (prefix, kind, tail) in zip(replacement, parts)):
            output.append(record)
        else:
            replacement[0].origin = record.origin
            output.extend(replacement)
    if any(remaining.values()):
        raise FormatError("workbook", "Unresolved BIFF target cell")
    return output


def _fix_indexes(records, offsets, selected, changes):
    positions, cursor = {}, 0
    for item in records:
        if item.origin >= 0:
            positions[item.origin] = cursor
        cursor += len(item.body) + 4
    all_positions, cursor = [], 0
    origin_indexes = {record.origin: index for index, record in enumerate(records) if record.origin >= 0}
    selected_end = min((value for value in offsets.values() if value > selected), default=math.inf)
    editable, depth = set(), 0
    for record in records:
        if not selected <= record.origin < selected_end:
            continue
        if record.kind == BOF:
            depth += 1
        elif record.kind == EOF:
            depth -= 1
        elif depth == 1 and record.kind in (ROW, DIMENSION):
            editable.add(id(record))
    changed_columns = {}
    for row, column in changes:
        changed_columns.setdefault(row - 1, []).append(column)
    for item in records:
        all_positions.append(cursor)
        cursor += len(item.body) + 4
    for index, item in enumerate(records):
        body = bytearray(item.body)
        if item.kind == BOUND:
            original = _u32(body)
            if original not in positions:
                raise FormatError("workbook", "Unresolved BIFF sheet offset")
            struct.pack_into("<I", body, 0, positions[original])
        elif item.kind == INDEX:
            if len(body) < 16 or (len(body) - 16) % 4:
                raise FormatError("workbook", "Malformed BIFF row-block index")
            for offset in range(12, len(body), 4):
                original = _u32(body, offset)
                if original:
                    if original not in positions:
                        raise FormatError("workbook", "Unresolved BIFF row-block pointer")
                    struct.pack_into("<I", body, offset, positions[original])
        elif item.kind == DBCELL:
            if len(body) < 4 or (len(body) - 4) % 2:
                raise FormatError("workbook", "Malformed BIFF row-block offsets")
            distance = _u32(body)
            if distance:
                first_origin = item.origin - distance
                first_index = origin_indexes.get(first_origin)
                if first_index is None or records[first_index].kind != ROW:
                    raise FormatError("workbook", "Unresolved BIFF first-row pointer")
                struct.pack_into("<I", body, 0, all_positions[index] - all_positions[first_index])
                rows = [(i, _u16(record.body)) for i, record in enumerate(records[first_index:index], first_index) if record.kind == ROW]
                if len(rows) != (len(body) - 4) // 2:
                    raise FormatError("workbook", "BIFF row-block count is inconsistent")
                cells = [(i, _u16(record.body)) for i, record in enumerate(records[first_index:index], first_index)
                         if record.kind in SINGLE_CELLS | {MULBLANK, MULRK}]
                previous = all_positions[first_index] + len(records[first_index].body) + 4
                for offset, (_, number) in enumerate(rows):
                    first_cell = next((i for i, row in cells if row >= number), index)
                    current = all_positions[first_cell]
                    difference = current - previous
                    if not 0 <= difference <= 65535:
                        raise FormatError("limit", "BIFF row block offset exceeds 65535 bytes")
                    struct.pack_into("<H", body, 4 + offset * 2, difference)
                    previous = current
        elif item.kind == ROW and id(item) in editable:
            number = _u16(body)
            columns = changed_columns.get(number, [])
            if columns and len(body) >= 6:
                struct.pack_into("<H", body, 2, min(_u16(body, 2), min(columns)))
                struct.pack_into("<H", body, 4, max(_u16(body, 4), max(columns) + 1))
        elif item.kind == DIMENSION and id(item) in editable:
            if len(body) >= 12 and changes:
                struct.pack_into("<H", body, 8, min(_u16(body, 8), min(column for _, column in changes)))
                struct.pack_into("<H", body, 10, max(_u16(body, 10), max(column for _, column in changes) + 1))
        item.body = bytes(body)
    return positions


def _append_workbook(raw, ole, stream_name, stream):
    """Append a regular stream and new allocation tables to a validated CFB.

    Existing storage trees, metadata and other stream sectors are untouched.
    Original allocation tables and old workbook remain unreachable slack; every
    export starts from the immutable source, so this never accumulates per edit.
    """
    import olefile
    size = ole.sector_size
    if size not in (512, 4096) or len(raw) % size:
        raise FormatError("workbook", "CFB sector alignment is invalid")
    entry = ole.direntries[ole._find(stream_name)]
    if entry is None:
        raise FormatError("workbook", "Workbook directory entry is missing")
    # Small workbook streams become regular streams; MiniFAT of other streams stays intact.
    stream = stream.ljust(max(4096, len(stream)), b"\0")
    old_count, new_count = len(raw) // size - 1, math.ceil(len(stream) / size)
    per_sector = size // 4
    fat_count, difat_count = 0, 0
    while True:
        next_fat = math.ceil((old_count + new_count + fat_count + difat_count) / per_sector)
        next_difat = math.ceil(max(0, next_fat - 109) / (per_sector - 1))
        if (next_fat, next_difat) == (fat_count, difat_count):
            break
        fat_count, difat_count = next_fat, next_difat
    first_fat = old_count + new_count
    first_difat = first_fat + fat_count
    final_count = first_difat + difat_count
    if (final_count + 1) * size > 64 * 1024 * 1024:
        raise FormatError("limit", "Rendered XLS container exceeds 64 MiB")
    fat = list(ole.fat[:old_count])
    fat.extend([olefile.FREESECT] * (fat_count * per_sector - len(fat)))
    for sector in range(old_count, old_count + new_count):
        fat[sector] = sector + 1 if sector + 1 < old_count + new_count else olefile.ENDOFCHAIN
    for sector in range(first_fat, first_difat):
        fat[sector] = olefile.FATSECT
    for sector in range(first_difat, final_count):
        fat[sector] = olefile.DIFSECT
    output = bytearray(raw)
    output.extend(stream.ljust(new_count * size, b"\0"))
    output.extend(struct.pack("<" + "I" * len(fat), *fat))
    remaining_fat = list(range(first_fat + 109, first_difat))
    for index in range(difat_count):
        values = remaining_fat[index * (per_sector - 1):(index + 1) * (per_sector - 1)]
        values += [olefile.FREESECT] * (per_sector - 1 - len(values))
        values.append(first_difat + index + 1 if index + 1 < difat_count else olefile.ENDOFCHAIN)
        output.extend(struct.pack("<" + "I" * per_sector, *values))
    struct.pack_into("<I", output, 44, fat_count)
    struct.pack_into("<I", output, 68, first_difat if difat_count else olefile.ENDOFCHAIN)
    struct.pack_into("<I", output, 72, difat_count)
    header_fat = list(range(first_fat, min(first_fat + 109, first_difat)))
    header_fat += [olefile.FREESECT] * (109 - len(header_fat))
    struct.pack_into("<109I", output, 76, *header_fat)
    directory_offset, sector = entry.sid * 128, ole.first_dir_sector
    seen = set()
    while directory_offset >= size:
        if sector in seen or not 0 <= sector < old_count:
            raise FormatError("workbook", "Invalid CFB directory chain")
        seen.add(sector)
        sector = ole.fat[sector]
        directory_offset -= size
    if not 0 <= sector < old_count:
        raise FormatError("workbook", "Invalid CFB directory sector")
    offset = (sector + 1) * size + directory_offset
    struct.pack_into("<I", output, offset + 116, old_count)
    struct.pack_into("<Q", output, offset + 120, len(stream))
    return bytes(output)


def write_xls(raw, workbook, sheet_name, changes):
    original = workbook.state["records"]
    offsets = workbook.state["offsets"]
    selected = offsets[sheet_name]
    end = min((value for value in offsets.values() if value > selected), default=math.inf)
    records = [Record(item.origin, item.kind, item.body) for item in original]
    sst_index = next((i for i, item in enumerate(records) if item.kind == SST), None)
    if sst_index is None:
        # Valid numeric-only workbooks can receive their first string table.
        sst_index = next(i for i, item in enumerate(records) if item.kind == EOF)
        records.insert(sst_index, Record(-1, SST, struct.pack("<II", 0, 0)))
    sst_end = sst_index + 1
    while sst_end < len(records) and records[sst_end].kind == CONTINUE:
        sst_end += 1
    table = records[sst_index:sst_end]
    if len(table[0].body) < 8:
        raise FormatError("workbook", "Truncated BIFF shared string header")
    total, unique = struct.unpack_from("<II", table[0].body)
    if unique > MAX_CELLS:
        raise FormatError("limit", "Workbook shared string count exceeds 1000000")
    locations, existing_strings = _SstCursor(table).strings(unique)
    values = [value for value in dict.fromkeys(changes.values()) if value not in existing_strings]
    appended, added_locations = _new_strings(values, first_capacity=MAX_RECORD - 8 if unique == 0 else MAX_RECORD)
    indexes = {**existing_strings, **{value: unique + index for index, value in enumerate(values)}}
    mapped_changes = {address: indexes[value] for address, value in changes.items()}
    if unique == 0 and appended:
        # Start the first string inside SST itself. A header-only SST followed
        # by a new string in CONTINUE is not understood by all BIFF8 readers.
        table[0].body += appended.pop(0).body
        all_locations = [(index, offset + 8 if index == 0 else offset) for index, offset in added_locations]
    else:
        all_locations = locations + [(len(table) + index, offset) for index, offset in added_locations]
    prefix = bytearray(table[0].body)
    struct.pack_into("<II", prefix, 0, total, unique + len(values))
    table[0].body = bytes(prefix)
    full_table = table + appended
    records[sst_index:sst_end] = full_table
    # ExtSST is a positional accelerator. Regenerate it for the complete table.
    records = [item for item in records if item.kind != EXTSST]
    interval = max((unique + len(values)) // 128 + 1, 8)
    ext_locations = all_locations[::interval]
    ext = Record(-1, EXTSST, struct.pack("<H", interval) + b"\0" * (8 * len(ext_locations)))
    last_table = next(index for index, item in enumerate(records) if item is full_table[-1])
    records.insert(last_table + 1, ext)
    records = _patch_cells(records, selected, end, mapped_changes, workbook.state["defaults"][sheet_name])
    # cstTotal counts cell references, including replacements only once.
    prefix = bytearray(table[0].body)
    struct.pack_into("<I", prefix, 0, sum(item.kind == LABELSST for item in records))
    table[0].body = bytes(prefix)
    _fix_indexes(records, offsets, selected, changes)
    positions, position = {}, 0
    for item in records:
        positions[id(item)] = position
        position += len(item.body) + 4
    extbody = bytearray(ext.body)
    for index, (record_index, offset) in enumerate(ext_locations):
        struct.pack_into("<IHH", extbody, 2 + index * 8, positions[id(full_table[record_index])] + offset, offset, 0)
    ext.body = bytes(extbody)
    stream = b"".join(item.packed() for item in records)
    with _ole(raw) as ole:
        rendered = _append_workbook(raw, ole, workbook.state["stream_name"], stream)
    # Independent container reopening verifies chains before returning an export.
    with _ole(rendered) as ole:
        if ole.openstream(workbook.state["stream_name"]).read()[:len(stream)] != stream:
            raise FormatError("workbook", "Rendered XLS workbook stream failed validation")
    return rendered
