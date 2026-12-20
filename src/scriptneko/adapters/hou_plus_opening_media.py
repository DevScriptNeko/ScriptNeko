# SPDX-License-Identifier: GPL-3.0-only
"""Admit a prepared Hou+ closed GOP using local stock structure and pinned FFmpeg."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import hou_plus_opening_policy as policy

from .bustafellows_priority_mp4_guard import avc_nal_kinds, boxes, children, sample_positions, sample_sizes, table, words
from .game_patch_tokyo_babel_mpeg import checked_copy, trace, trusted_tools


def require(condition, detail, code='invalid'):
    if not condition:
        raise GameAssetError(code, detail)


def selections(plan, extras, profile_lookup):
    selected = {}
    authored = {item['name']: item for item in plan['files'] if item['name'] == item['path']}
    for upload in extras:
        prefix, _, clip = upload['path'].partition('/')
        if prefix.casefold() != policy.FOLDER:
            continue
        require(prefix == policy.FOLDER and clip in policy.MOVIES and clip not in selected,
                'Unknown or repeated Hou+ prepared MP4')
        locale, size, checksum, *_ = policy.MOVIES[clip]
        profile = profile_lookup()
        path = policy.MOVIE_DIR + clip
        source = authored.get(path, {})
        require((profile['profile_id'], profile['version']) == policy.identity(locale)
                and (source.get('size'), source.get('sha256')) == (size, checksum)
                and any(item['name'] == path and item['archive']['codec_id'] == 'vn_mgscript:loose'
                        for item in profile['sources']),
                'Select the matching Hou+ locale and capture its exact original MP4', 'lineage')
        require(upload['size'] == size, 'Prepared Hou+ MP4 size must equal stock', 'limit')
        selected[clip] = upload
    return selected


def layout(data):
    top = tuple(boxes(data, 0, len(data)))
    require(tuple(row[0] for row in top) == (b'ftyp', b'free', b'mdat', b'moov'),
            'Unsupported Hou+ MP4 atom sequence')
    extent = top[2][1:]
    selectors, tracks, sync = [], {}, ()
    for kind, first, last in boxes(data, *top[3][1:]):
        if kind != b'trak':
            continue
        media = children(data, *children(data, first, last)[b'mdia'])
        begin, end = media[b'hdlr']
        require(end - begin >= 12, 'Truncated Hou+ track handler')
        handler = bytes(data[begin+8:begin+12])
        require(handler not in tracks, 'Duplicate Hou+ track handler')
        tables = children(data, *children(data, *media[b'minf'])[b'stbl'])
        sizes = sample_sizes(data, tables[b'stsz'])
        tracks[handler] = sample_positions(data, tables, sizes, extent)
        selectors.extend(bounds for kind, bounds in tables.items()
                         if kind in {b'stco', b'co64'} or (kind == b'stsz' and handler == b'vide'))
        if handler == b'vide':
            first_key, count = table(data, tables[b'stss'], 4)
            sync = tuple(row - 1 for row in words(data, first_key, count))
            require(sync[0] == 0 and sync[-1] < len(sizes) and all(a < b for a, b in zip(sync, sync[1:])),
                    'Invalid Hou+ MP4 sync sample table')
    require(tuple(tracks) == (b'vide', b'soun') and len(selectors) == 3,
            'Hou+ requires one native AVC stream and one native AAC stream')
    immutable = []
    cursor = extent[1]
    for first, last in sorted(selectors):
        immutable.append(data[cursor:first])
        cursor = last
    immutable.append(data[cursor:])
    return extent, tuple(immutable), tracks, sync


def structural(before, after, facts, checkpoint):
    _, size, _, window, _, count, ranges = facts
    require(len(before) == len(after) == size, 'Hou+ MP4 size differs from stock')
    a, b = memoryview(before), memoryview(after)
    try:
        mdat, protected, old, sync = layout(a)
        new_mdat, new_protected, new, new_sync = layout(b)
    except (KeyError, ValueError) as error:
        raise GameAssetError('invalid', 'Invalid Hou+ MP4 sample layout') from error
    require(mdat == new_mdat and protected == new_protected and sync == new_sync,
            'A prepared Hou+ MP4 changed immutable metadata or clocks')
    start, stop = window
    require(start in sync and sync.index(start) + 1 < len(sync) and sync[sync.index(start) + 1] == stop,
            'The Hou+ edit is outside its qualified closed GOP')
    require(len(old[b'vide']) == len(new[b'vide']) == count and len(old[b'soun']) == len(new[b'soun']) == 4080,
            'The Hou+ edit changed the native track sample counts')
    cursor = 0
    for position, length in ranges:
        require(a[cursor:position] == b[cursor:position], 'A prepared Hou+ MP4 changed unapproved bytes')
        cursor = position + length
    require(a[cursor:] == b[cursor:], 'A prepared Hou+ MP4 changed unapproved bytes')

    def ordered(tracks):
        return sorted((lo, hi, track, index) for track, samples in tracks.items()
                      for index, (lo, hi) in enumerate(samples))

    first = next_position = mdat[0]
    changed = False
    for previous, reencoded in zip(ordered(old), ordered(new), strict=True):
        checkpoint()
        lo, hi, track, index = previous
        new_lo, new_hi, new_track, new_index = reencoded
        require((track, index) == (new_track, new_index) and first <= lo and next_position <= new_lo
                and a[first:lo] == b[next_position:new_lo], 'A prepared Hou+ MP4 changed media interleaving or padding')
        before_sample, after_sample = a[lo:hi], b[new_lo:new_hi]
        if track == b'vide' and start <= index < stop:
            expected = 5 if index == start else 1
            allowed = {6, 12} if index == stop - 1 else {6}
            try:
                require(expected in avc_nal_kinds(before_sample) and avc_nal_kinds(after_sample) - allowed == {expected},
                        'An AVC sample changed its native GOP dependencies')
            except ValueError as error:
                raise GameAssetError('invalid', 'A prepared Hou+ MP4 has a malformed AVC access unit') from error
            changed = changed or before_sample != after_sample
        else:
            require(before_sample == after_sample, 'A protected Hou+ audio or picture sample changed')
        first, next_position = hi, new_hi
    require(changed and a[first:mdat[1]] == b[next_position:mdat[1]], 'The Hou+ MP4 edit has no changes or modified padding')


def decoded(decoder, path, output, checkpoint, dimensions, count):
    args = ('-v', 'error', '-nostdin', '-err_detect', 'explode', '-xerror', '-protocol_whitelist', 'file',
            '-f', 'mov', '-threads', '2', '-copyts', '-i', path, '-map', '0:v:0', '-an', '-fps_mode', 'passthrough',
            '-enc_time_base:v', 'demux', '-threads:v', '1', '-pix_fmt', 'yuv420p', '-c:v', 'rawvideo',
            '-f', 'framehash', '-hash', 'sha256', '-')
    capture = trace(decoder, args, output, checkpoint, maximum=1024**2)
    width, height = dimensions
    require(b'#tb 0: 1/90000' in capture and f'#dimensions 0: {width}x{height}'.encode() in capture,
            'Hou+ MP4 native picture dimensions or timebase changed')
    size = str(width * height * 3 // 2).encode()
    rows = [tuple(cell.strip() for cell in line.split(b',')) for line in capture.splitlines() if not line.startswith(b'#')]
    require(len(rows) == count and all(len(row) == 6 and row[0] == b'0' and row[4] == size and len(row[5]) == 64
            for row in rows), 'Unexpected Hou+ native frame count or layout')
    return rows


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, checkpoint):
    selected = selections(plan, extras, lambda: profile)
    if not selected:
        yield outputs, extras
        return
    updates = {}
    native = {row['name']: row for row in outputs}
    with TemporaryDirectory(dir=scratch, prefix='sn-hou-plus-opening-') as folder, trusted_tools(checkpoint) as (decoder, _):
        room = Path(folder)
        for clip, upload in selected.items():
            facts = policy.MOVIES[clip]
            _, size, sha, (start, stop), dimensions, count, _ = facts
            path = policy.MOVIE_DIR + clip
            baseline = native.get(path, {})
            require((baseline.get('sha256'), baseline.get('size')) == (sha, size),
                    'The prepared Hou+ MP4 would overwrite a native edit', 'conflict')
            original = room / 'original.mp4'
            stock, verify = originals[path], room / 'prepared.mp4'
            checked_copy(stock, original, {'size': size, 'sha256': sha}, size, checkpoint, code='source_changed')
            evidence = {key: upload[key] for key in ('size', 'sha256')}
            checked_copy(upload['source'], verify, evidence, size, checkpoint, code='upload_changed')
            with open_readonly(original.parent, original.name, prevent_changes=True) as a, open_readonly(
                    verify.parent, verify.name, prevent_changes=True) as b:
                structural(a.read(size), b.read(size), facts, checkpoint)
                prior = decoded(decoder, original, room / 'stock.frames', checkpoint, dimensions, count)
                after = decoded(decoder, verify, room / 'prepared.frames', checkpoint, dimensions, count)
            require([row[:-1] for row in prior] == [row[:-1] for row in after]
                    and prior[:start] == after[:start] and prior[stop:] == after[stop:]
                    and prior[start:stop] != after[start:stop], 'The Hou+ prepared MP4 changed unapproved frames or clocks')
            updates[path] = {**baseline, **evidence, 'path': verify}
        used = {row['path'] for row in selected.values()}
        yield [updates.get(row['name'], row) for row in outputs], [row for row in extras if row['path'] not in used]


@contextmanager
def after(previous, profile, plan, originals, scratch, checkpoint):
    with previous as (outputs, extras), prepare(profile, plan, outputs, originals, extras, scratch, checkpoint) as result:
        yield result
