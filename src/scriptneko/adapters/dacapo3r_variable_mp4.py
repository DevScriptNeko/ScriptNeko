# SPDX-License-Identifier: GPL-3.0-only
"""Independently qualify prepared AVC groups in pinned Da Capo Steam clips."""

from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from struct import iter_unpack, pack, unpack_from

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace, trusted_tools
from scriptneko.game_library.paths import open_readonly
from scriptneko.sdk import GameAssetError


MIB = 1024**2
MAX_SAMPLES = 25_000
MAX_INDEX = 2 * MIB
MAX_REPLACEMENTS = 16 * MIB
MAX_SAMPLE = 2 * MIB
CONTAINERS = (b'moov', b'trak', b'mdia', b'minf', b'stbl')


@dataclass(frozen=True)
class Slot:
    digest: str
    size: int
    window: tuple[int, int]


@dataclass(frozen=True)
class FinalSlot(Slot):
    video_samples: int
    audio_samples: int
    video_ticks: int


SLOTS = {
    'shot001_2.mp4': FinalSlot('abc27523ebf43894aa84eb35fe6fde8995c0a8ee550b9905722e5bb551694206', 5942252, (225, 286), 286, 410, 858858),
    'shot003all.mp4': Slot('957b8d3e0efa6ee1f45e05eaad75b50212ff993af26bc78674ed66f4f9a1e2b6', 25250510, (842, 878)),
    'shot007_1.mp4': Slot('b53bf803d8a59acf6ff35602f512e0a770effaf2cf3a2b6888492eb7132f3c69', 13126137, (244, 278)),
    'shot008_1.mp4': Slot('af3c65c45d62ab4888b09e7d42f73296ad7a2aeefd94cc07dbef72175814e0e8', 6408723, (300, 429)),
    'dc3_v1.mp4': Slot('54fda6e597f60093d18ebddc2100567e2e041eaff4ce342797fbaff59ab3fe85', 75990539, (953, 993)),
    'dc3_v2.mp4': Slot('89d3b157b2f9bfa2ea0f92f0ca13f692ab8e3e13c485f702fafca5d3ff27d057', 39829354, (1199, 1499)),
    'dc3_v4.mp4': Slot('967f71b9ab135c244b49eb25b300b50c70cb2a172284bf834b7f7853aef46e69', 57799016, (77, 377)),
}


@dataclass(frozen=True)
class Atom:
    kind: bytes
    start: int
    end: int


@dataclass(frozen=True)
class Lane:
    tree: tuple[Atom, ...]
    header: bytes
    tables: tuple[Atom, ...]


@dataclass(frozen=True)
class Proof:
    source_sha256: str
    output_sha256: str
    source_size: int
    output_size: int
    stock_ranges: tuple[tuple[int, int, int], ...]
    replaced_video: int
    resized_video: int
    video_samples: int
    audio_samples: int


def require(check, message, code='invalid'):
    if not check:
        raise GameAssetError(code, message)


def atoms(raw, start, end):
    output = []
    while start < end:
        require(end - start >= 8 and len(output) < 48, 'Invalid bounded MP4 atom list')
        extent, kind = unpack_from('>I4s', raw, start)
        require(8 <= extent <= end - start, 'Unsupported or truncated MP4 atom')
        output.append(Atom(kind, start, start + extent))
        start += extent
    return tuple(output)


def children(raw, parent):
    return atoms(raw, parent.start + 8, parent.end)


def body(raw, atom):
    return raw[atom.start + 8:atom.end]


def unique(items, kind):
    found = [item for item in items if item.kind == kind]
    require(len(found) == 1, 'A required MP4 atom is missing or ambiguous')
    return found[0]


def tracks(raw, movie):
    require(movie.end - movie.start <= MAX_INDEX, 'MP4 index exceeds its qualified extent')
    lanes = []
    for track in (item for item in children(raw, movie) if item.kind == b'trak'):
        media = unique(children(raw, track), b'mdia')
        fields = children(raw, media)
        media_type = body(raw, unique(fields, b'hdlr'))
        require(len(media_type) >= 12, 'Truncated MP4 track handler')
        handler = bytes(media_type[8:12])
        medium = unique(fields, b'minf')
        index = unique(children(raw, medium), b'stbl')
        tables = children(raw, index)
        table_types = [table.kind for table in tables]
        exact_tables = [b'stsd', b'stts', b'stsc', b'stsz', b'stco']
        if handler == b'vide':
            exact_tables[2:2] = [b'stss', b'ctts']
        require(table_types == exact_tables, 'Unexpected MP4 sample tables')
        description = body(raw, unique(tables, b'stsd'))
        require(len(description) >= 16 and description[:8] == pack('>II', 0, 1)
                and description[12:16] == (b'avc1' if handler == b'vide' else b'mp4a'),
                'Unexpected MP4 sample description')
        lanes.append(Lane((track, media, medium, index), handler, tables))
    require([lane.header for lane in lanes] == [b'vide', b'soun'], 'Expected AVC and AAC MP4 tracks')
    return lanes


def entries(raw, lane, kind, fmt, width, *, sizes=False):
    table = body(raw, unique(lane.tables, kind))
    head = 12 if sizes else 8
    require(len(table) >= head and table[:head - 4] == b'\0' * (head - 4),
            'Unexpected MP4 sample table header')
    count = unpack_from('>I', table, head - 4)[0]
    require(0 < count <= MAX_SAMPLES and len(table) == head + width * count,
            'MP4 sample table exceeds its bounded extent')
    return tuple(iter_unpack(fmt, table[head:]))


def words(raw, lane, kind):
    return tuple(item[0] for item in entries(raw, lane, kind, '>I', 4, sizes=kind == b'stsz'))


def expanded(raw, lane, kind, count):
    table = entries(raw, lane, kind, '>II', 8)
    require(all(run > 0 for run, _ in table) and sum(run for run, _ in table) == count,
            'MP4 timing runs do not cover exactly the sample table')
    return tuple(value for run, value in table for _ in range(run))


def positions(raw, lane, sizes, offsets, mdat):
    rules = entries(raw, lane, b'stsc', '>III', 12)
    starts = [rule[0] for rule in rules]
    require(starts[0] == 1 and starts[-1] <= len(offsets) and starts == sorted(set(starts))
            and all(count > 0 and description == 1 for _, count, description in rules),
            'Unsupported MP4 chunk mapping')
    output = []
    for index, start in enumerate(offsets, 1):
        slots = rules[bisect_right(starts, index) - 1][1]
        at = len(output)
        require(at + slots <= len(sizes), 'MP4 chunk exceeds the sample count')
        for size in sizes[at:at + slots]:
            require(0 < size <= MAX_SAMPLE and mdat.start + 8 <= start <= mdat.end - size,
                    'MP4 media sample lies outside the bounded payload')
            output.append((start, start + size))
            start += size
    require(len(output) == len(sizes), 'MP4 chunks do not cover the sample table')
    return output


def require_media_order(lanes):
    combined = sorted(span for lane in lanes for span in lane)
    require(all(a[1] <= b[0] for a, b in zip(combined, combined[1:])),
            'MP4 tracks have overlapping samples')


def clock(raw, video, count, window):
    ticks = expanded(raw, video, b'stts', count)
    require(all(tick > 0 for tick in ticks), 'Invalid AVC sample duration')
    shown = expanded(raw, video, b'ctts', count)
    keys = words(raw, video, b'stss')
    start, stop = window
    require(keys == tuple(sorted(set(keys))) and keys[-1] <= count and
            tuple(key for key in keys if start + 1 <= key <= stop + 1) == (start + 1, stop + 1),
            'Prepared AVC window is not a closed stock GOP')
    return ticks, shown


def validate_presentation(ticks, stock, candidate, window):
    start, stop = window
    require(candidate[:start] == stock[:start] and candidate[stop:] == stock[stop:],
            'Prepared AVC changed an untouched composition timestamp')
    result = []
    for offsets in (stock, candidate):
        time = 0
        presentation = []
        for tick, offset in zip(ticks, offsets, strict=True):
            presentation.append(time + offset)
            time += tick
        selected = sorted(presentation[start:stop])
        require(len(set(selected)) == len(selected) and max(presentation[:start], default=-1) < selected[0]
                and selected[-1] < min(presentation[stop:]),
                'Prepared AVC shuffled presentation beyond the closed GOP')
        result.append(selected)
    require(result[0] == result[1], 'Prepared AVC changed the closed GOP presentation times')


def avc_sample(sample, first):
    position = 0
    nals = []
    while position < len(sample):
        require(len(sample) - position >= 5 and len(nals) < 64, 'Truncated or excessive AVC NAL list')
        size = unpack_from('>I', sample, position)[0]
        position += 4
        require(0 < size <= len(sample) - position and sample[position] & 128 == 0,
                'Invalid length-prefixed AVC NAL')
        nals.append(sample[position] & 31)
        position += size
    expected = {5, 7, 8} if first else {1}
    require(set(nals) == expected and (not first or nals[:2] == [7, 8] and nals.count(7) == nals.count(8) == 1),
            'Prepared AVC sample introduces an unqualified NAL structure')


class Exact:
    def __init__(self, original, prepared, checkpoint):
        self.original = original
        self.prepared = prepared
        self.checkpoint = checkpoint
        self.cursor = 0
        self.ranges = []

    def expect(self, expected, message):
        for offset in range(0, len(expected), MIB):
            self.checkpoint()
            segment = expected[offset:offset + MIB]
            require(self.prepared[self.cursor:self.cursor + len(segment)] == segment, message)
            self.cursor += len(segment)

    def copy(self, start, end):
        extent = end - start
        if not extent:
            return
        cursor = self.cursor
        self.expect(self.original[start:end], 'Prepared MP4 modifies stock bytes outside the allowed samples and table changes')
        if self.ranges and self.ranges[-1][0] + self.ranges[-1][2] == start and \
                self.ranges[-1][1] + self.ranges[-1][2] == cursor:
            old, new, count = self.ranges[-1]
            self.ranges[-1] = old, new, count + extent
        else:
            self.ranges.append((start, cursor, extent))

    def table(self, atom, data):
        if self.original[atom.start:atom.end] == data:
            self.copy(atom.start, atom.end)
        else:
            self.expect(data, 'Prepared MP4 contains a noncanonical sample table')


def packed_table(kind, prefix, values, fmt):
    payload = pack('>I', 0) + prefix + pack('>I', len(values)) + b''.join(pack(fmt, *row) for row in values)
    return pack('>I4s', len(payload) + 8, kind) + payload


def index_composition(compare, raw, root, replacement):
    children_by_start = {}

    def count_bytes(atom):
        if atom.start in replacement:
            return len(replacement[atom.start])
        if atom.kind in CONTAINERS:
            inside = children(raw, atom)
            size = 8 + sum(count_bytes(child) for child in inside)
            children_by_start[atom.start] = (inside, size)
            return size
        return atom.end - atom.start

    def exact(atom):
        if atom.start in replacement:
            compare.table(atom, replacement[atom.start])
        elif atom.start in children_by_start:
            inside, size = children_by_start[atom.start]
            compare.table(Atom(atom.kind, atom.start, atom.start + 8), pack('>I4s', size, atom.kind))
            for child in inside:
                exact(child)
        else:
            compare.copy(atom.start, atom.end)

    count_bytes(root)
    exact(root)


def final_presentation(raw, video, slot, before_audio, candidate):
    start, stop = slot.window
    keys = words(raw, video, b'stss')
    require(stop == slot.video_samples and len(before_audio) == slot.audio_samples
            and keys == tuple(sorted(set(keys))) and keys[-1] == start + 1,
            'The terminal AVC group does not end at the pinned stock sample boundary')
    ticks = expanded(raw, video, b'stts', stop)
    stock = expanded(raw, video, b'ctts', stop)
    require(all(tick == 3003 for tick in ticks) and sum(ticks) == slot.video_ticks
            and candidate[:start] == stock[:start],
            'The terminal AVC group changed its fixed stock decode or prefix presentation clock')

    def timeline(offsets):
        return [index * 3003 + offset for index, offset in enumerate(offsets)]

    baseline, revised = map(timeline, (stock, candidate))
    expected = list(range(min(baseline), min(baseline) + slot.video_ticks, 3003))
    require(sorted(baseline) == expected and sorted(revised[start:]) == expected[start:]
            and max(baseline[:start]) < expected[start],
            'The terminal AVC group changed the stock presentation through end of stream')


def canonical(source, prepared, slot, checkpoint):
    require(len(source) == slot.size and sha256(source).hexdigest() == slot.digest,
            'The exact qualified stock MP4 is required', 'lineage')
    require(slot.size <= len(prepared) <= slot.size + MAX_REPLACEMENTS,
            'Prepared MP4 exceeds its qualified file extent', 'limit')
    stock_atoms = atoms(source, 0, len(source))
    candidate_atoms = atoms(prepared, 0, len(prepared))
    names = [b'ftyp', b'free', b'mdat', b'moov']
    require([item.kind for item in stock_atoms] == names and
            [item.kind for item in candidate_atoms] in (names, [*names, b'free']),
            'Unexpected top-level prepared MP4 atoms')
    stock_mdat, stock_movie = stock_atoms[2:]
    new_mdat, new_movie = candidate_atoms[2:4]
    video, audio = tracks(source, stock_movie)
    new_video, new_audio = tracks(prepared, new_movie)
    old_sizes = [words(source, lane, b'stsz') for lane in (video, audio)]
    new_sizes = [words(prepared, lane, b'stsz') for lane in (new_video, new_audio)]
    old_chunks = [words(source, lane, b'stco') for lane in (video, audio)]
    new_chunks = [words(prepared, lane, b'stco') for lane in (new_video, new_audio)]
    start, stop = slot.window
    terminal = type(slot) is FinalSlot and slot is SLOTS['shot001_2.mp4']
    end = len(old_sizes[0])
    closed = 0 < start < stop == end if terminal else start < stop < end
    require(closed and
            len(new_sizes[0]) == len(old_sizes[0]) and new_sizes[1] == old_sizes[1] and
            new_sizes[0][:start] == old_sizes[0][:start] and new_sizes[0][stop:] == old_sizes[0][stop:] and
            tuple(map(len, new_chunks)) == tuple(map(len, old_chunks)),
            'Prepared MP4 changes audio or untouched video sample sizes')
    require(sum(new_sizes[0][start:stop]) <= MAX_REPLACEMENTS, 'Prepared AVC samples exceed their total extent', 'limit')
    old_pos = [positions(source, lane, sizes, offsets, stock_mdat)
               for lane, sizes, offsets in zip((video, audio), old_sizes, old_chunks, strict=True)]
    new_pos = [positions(prepared, lane, sizes, offsets, new_mdat)
               for lane, sizes, offsets in zip((new_video, new_audio), new_sizes, new_chunks, strict=True)]
    require_media_order(old_pos)
    require_media_order(new_pos)
    new_ctts = expanded(prepared, new_video, b'ctts', len(old_sizes[0]))
    if terminal:
        final_presentation(source, video, slot, old_sizes[1], new_ctts)
    else:
        ticks, ctts = clock(source, video, len(old_sizes[0]), slot.window)
        validate_presentation(ticks, ctts, new_ctts, slot.window)

    swaps = []
    shifts = [0]
    changed = resized = 0
    for index, (before, after) in enumerate(zip(old_pos[0][start:stop], new_pos[0][start:stop], strict=True)):
        old_start, old_end = before
        new_start, new_end = after
        require(not swaps or old_start >= swaps[-1][1], 'Approved samples are out of physical order')
        sample = prepared[new_start:new_end]
        avc_sample(sample, index == 0)
        changes = source[old_start:old_end] != sample
        changed += changes
        resized += old_end - old_start != len(sample)
        swaps.append((old_start, old_end, new_start, sample, changes))
        shifts.append(shifts[-1] + len(sample) - (old_end - old_start))
    require(changed and resized, 'Prepared MP4 does not contain a variable-length AVC edit')
    end_points = [item[1] for item in swaps]

    def relocate(position):
        preceding = bisect_right(end_points, position)
        require(preceding == len(swaps) or position <= swaps[preceding][0],
                'An MP4 chunk begins inside an edited video sample')
        return position + shifts[preceding]

    offsets = [tuple(map(relocate, lane)) for lane in old_chunks]
    require(offsets == new_chunks, 'Prepared MP4 chunk offsets differ from canonical relocation')
    video_tables = {
        unique(video.tables, b'stsz').start: packed_table(
            b'stsz', pack('>I', 0), [(size,) for size in new_sizes[0]], '>I'),
        unique(video.tables, b'ctts').start: packed_table(
            b'ctts', b'', [(sum(1 for _ in run), time) for time, run in groupby(new_ctts)], '>II'),
    }
    for lane, chunks in zip((video, audio), offsets, strict=True):
        video_tables[unique(lane.tables, b'stco').start] = packed_table(
            b'stco', b'', [(chunk,) for chunk in chunks], '>I')

    comparison = Exact(source, prepared, checkpoint)
    comparison.copy(0, stock_mdat.start)
    comparison.expect(pack('>I4s', stock_mdat.end - stock_mdat.start + shifts[-1], b'mdat'),
                      'Prepared MP4 has a noncanonical media extent')
    cursor = stock_mdat.start + 8
    for first, last, target, sample, changed_sample in swaps:
        comparison.copy(cursor, first)
        require(comparison.cursor == target, 'Prepared AVC sample appears at a noncanonical offset')
        if changed_sample:
            comparison.expect(sample, 'Prepared AVC sample does not match its canonical location')
        else:
            comparison.copy(first, last)
        cursor = last
    comparison.copy(cursor, stock_mdat.end)
    index_composition(comparison, source, stock_movie, video_tables)
    if comparison.cursor < len(source):
        reserve = max(8, len(source) - comparison.cursor)
        comparison.expect(pack('>I4s', reserve, b'free'), 'Prepared MP4 has noncanonical trailing padding')
        comparison.copy(0, reserve - 8)
    require(comparison.cursor == len(prepared), 'Unexpected bytes after the canonical prepared MP4')

    final_ranges = tuple(comparison.ranges)
    starts = tuple(item[1] for item in final_ranges)
    # Both physical lanes must map back to stock, beyond the edited video GOP.
    for lane in (0, 1):
        for index, ((first, last), (target, target_end)) in enumerate(zip(old_pos[lane], new_pos[lane], strict=True)):
            if lane == 0 and start <= index < stop:
                continue
            containing = bisect_right(starts, target) - 1
            require(containing >= 0, 'An untouched MP4 sample is outside all stock ranges')
            old, new, extent = final_ranges[containing]
            require(target - new == first - old and target_end - target == last - first
                    and target_end <= new + extent, 'An untouched MP4 sample would not be carried by exact stock copy')
    return Proof(slot.digest, sha256(prepared).hexdigest(), len(source), len(prepared), final_ranges,
                 changed, resized, len(old_sizes[0]), len(old_sizes[1]))


def native_frames(decoder, movie, output, checkpoint, frame_count):
    args = ('-nostdin', '-v', 'error', '-err_detect', 'explode', '-xerror',
            '-protocol_whitelist', 'file', '-f', 'mov', '-threads', '2', '-copyts', '-i', movie,
            '-map', '0:v:0', '-an', '-fps_mode', 'passthrough', '-enc_time_base:v', 'demux',
            '-threads:v', '1', '-pix_fmt', 'yuv420p', '-c:v', 'rawvideo', '-f', 'framehash', '-hash', 'sha256', '-')
    raw = trace(decoder, args, output, checkpoint, maximum=4 * MIB)
    lines = raw.splitlines()
    shape = [line for line in lines if line.startswith((b'#dimensions 0: ', b'#tb 0: '))]
    require(len(shape) == 2 and b'#tb 0: 1/90000' in shape, 'Unexpected prepared MP4 frame dimensions or clock')
    rows = [tuple(field.strip() for field in line.split(b',')) for line in lines if not line.startswith(b'#')]
    require(len(rows) == frame_count and all(len(row) == 6 and row[0] == b'0' and len(row[5]) == 64 for row in rows),
            'Unexpected prepared MP4 decoded frame count')
    return shape, rows


def validate(slot_name, source_path, prepared_path, scratch, checkpoint):
    slot = SLOTS.get(slot_name)
    require(slot is not None, 'The MP4 is outside the qualified Da Capo credit slots')
    source_path, prepared_path, scratch = map(Path, (source_path, prepared_path, scratch))
    with (open_readonly(source_path.parent, source_path.name, prevent_changes=True, writable_parents=True) as source,
          open_readonly(prepared_path.parent, prepared_path.name, prevent_changes=True, writable_parents=True) as prepared):
        stock = memoryview(source.read(slot.size + 1))
        candidate = memoryview(prepared.read(slot.size + MAX_REPLACEMENTS + 1))
        proof = canonical(stock, candidate, slot, checkpoint)
        del stock, candidate
        with trusted_tools(checkpoint) as (decoder, _):
            stock_shape, before = native_frames(decoder, source_path, scratch / 'stock.frames', checkpoint, proof.video_samples)
            prepared_shape, after = native_frames(decoder, prepared_path, scratch / 'prepared.frames', checkpoint, proof.video_samples)
        first, stop = slot.window
        require(stock_shape == prepared_shape and before[:first] == after[:first] and before[stop:] == after[stop:],
                'Prepared MP4 changes an unqualified decoded picture')
        # stts is exact. FFmpeg can attach its duration field to a different decoded
        # picture inside a legal reorder, while the underlying presentation is exact.
        require([row[:3] + row[4:5] for row in before] == [row[:3] + row[4:5] for row in after]
                and Counter(row[3] for row in before) == Counter(row[3] for row in after),
                'Prepared MP4 changes decoded picture timing')
        require(any(old[5] != new[5] for old, new in zip(before[first:stop], after[first:stop], strict=True)),
                'Prepared MP4 contains no visible picture edit')
    return proof

