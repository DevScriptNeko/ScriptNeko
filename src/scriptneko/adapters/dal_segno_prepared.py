# SPDX-License-Identifier: GPL-3.0-only
"""Bounded local validation and stock-relative transport for two Dal Segno openings."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import tables, trace, trusted_tools
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError


PROFILE = ('vn_dal_segno_base_crm:en-native-paired-mpeg-opening-qa', '1.6.0')
PREFIX = 'scriptneko-dal-segno-prepared-mpeg/'
MOVIES = 'AdvData/MOVIE/'
SCOPE_SHA = '46dc8ef2098b938f5b838842f9aa99f83c7e0d2bce306854a23c530d046a2044'
SCOPE_RAW = Path(__file__).with_name('dal_segno_mpeg_scope.json').read_bytes()
if sha256(SCOPE_RAW).hexdigest() != SCOPE_SHA:
    raise ValueError('Dal Segno physical picture map differs from qualified scope')
SCOPE = json.loads(SCOPE_RAW)
LIMIT = 137 * 1024**2
TRACE_LIMIT = 4 * 1024**2


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code, message)


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def stock(movie):
    return {key: movie[key] for key in ('sha256', 'size')}


def selected(plan, files, profile):
    claims = {}
    captured = {row['name']: row for row in plan['files'] if row['name'] == row['path']}
    for row in files:
        if not row['path'].startswith(PREFIX):
            continue
        key = row['path'][len(PREFIX):]
        baseline = captured.get(MOVIES + key, {})
        require(matches(profile) and key in SCOPE and key not in claims,
                'Prepared MPEG must belong to its declared Dal Segno opening profile')
        movie = SCOPE[key]
        require(row['size'] == movie['size'] and all(baseline.get(k) == v for k, v in stock(movie).items()),
                'Prepared MPEG size or captured Dal Segno stock differs from its qualified edition')
        claims[key] = row
    return claims


def read_exact(stream, size):
    data = stream.read(size)
    require(len(data) == size, 'Truncated Dal Segno program stream')
    return data


def structure(before, after, movie, checkpoint):
    cursor = 0
    before.seek(0)
    after.seek(0)
    remaining = movie['size']
    changed = False
    for position, width in (*movie['ranges'], (remaining, 0)):
        while cursor < position:
            checkpoint()
            count = min(position - cursor, 1024 * 1024)
            require(read_exact(before, count) == read_exact(after, count),
                    'Prepared Dal Segno MPEG modified bytes outside its fixed picture ranges')
            cursor += count
        if read_exact(before, width) != read_exact(after, width):
            changed = True
        cursor += width
    require(changed and not before.read(1) and not after.read(1),
            'Prepared Dal Segno MPEG contains no picture change or has a different length')
    for header in movie['headers']:
        old = bytearray()
        new = bytearray()
        for position in header:
            before.seek(position)
            after.seek(position)
            old.extend(read_exact(before, 1))
            new.extend(read_exact(after, 1))
        require(old[:7] == new[:7] and old[7] >> 3 == new[7] >> 3,
                'Prepared Dal Segno MPEG changed picture order, type, start code or VBV timing')


def decoded_frames(decoder, path, room, label, movie, check):
    raw = trace(decoder, ('-v', 'error', '-nostdin', '-xerror', '-err_detect', 'explode',
                          '-protocol_whitelist', 'file', '-f', 'mpeg', '-copyts',
                          '-threads', '2', '-i', path, '-map', '0:v:0',
                          '-fps_mode', 'passthrough', '-enc_time_base:v', 'demux',
                          '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'framehash',
                          '-hash', 'sha256', 'pipe:1'), room / f'{label}.frames', check, maximum=TRACE_LIMIT)
    lines = raw.splitlines()
    require(b'#dimensions 0: 1280x720' in lines, 'Unexpected decoded Dal Segno MPEG geometry')
    rows = [tuple(value.strip() for value in line.split(b',')) for line in lines if not line.startswith(b'#')]
    require(len(rows) == movie['frames'] and all(len(row) == 6 for row in rows),
            'Unexpected Dal Segno decoded frame count')
    return [row for row in lines if row.startswith(b'#')], rows


def compare_streams(before, after):
    streams, file, packets = before
    out_streams, out_file, out_packets = after
    require(streams == out_streams and file == out_file and len(packets) == len(out_packets),
            'Prepared Dal Segno MPEG changed stream metadata, clocks or packet count')
    expected = [('video', 'mpeg1video'), ('audio', 'mp2')]
    require(sorted((r['codec_type'], r['codec_name']) for r in streams) == sorted(expected),
            'Unexpected Dal Segno program stream codec')
    video, = [r for r in streams if r['codec_type'] == 'video']
    require((video['width'], video['height'], video['pix_fmt']) == (1280, 720, 'yuv420p'),
            'Unexpected Dal Segno video parameters')
    for first, second in zip(packets, out_packets, strict=True):
        keys = ('stream_index', 'pts', 'dts', 'duration', 'flags', 'size', 'pos')
        require(all(first.get(k) == second.get(k) for k in keys),
                'Prepared Dal Segno MPEG altered packet positions or time')
        if first['stream_index'] != video['index']:
            require(first['data_hash'] == second['data_hash'], 'Prepared Dal Segno MPEG altered audio')


def validate(before, after, record, target, scratch, checkpoint):
    original_size = stock(record)
    with (open_readonly(before.parent, before.name, prevent_changes=True, writable_parents=True) as baseline,
          open_readonly(after.parent, after.name, prevent_changes=True, writable_parents=True) as prepared):
        require(hash_stream(baseline, LIMIT, checkpoint) == original_size,
                'Dal Segno source changed after capture', 'source_changed')
        require(hash_stream(prepared, LIMIT, checkpoint) == target,
                'Prepared Dal Segno opening changed after upload', 'upload_changed')
        structure(baseline, prepared, record, checkpoint)
        with TemporaryDirectory(dir=scratch, prefix='sn-dal-mpeg-check-') as folder, trusted_tools(checkpoint) as (decoder, probe):
            room = Path(folder)
            left = tables(probe, before, room / 'source.packets', checkpoint)
            right = tables(probe, after, room / 'prepared.packets', checkpoint)
            compare_streams(left, right)
            header, first = decoded_frames(decoder, before, room, 'source', record, checkpoint)
            new_header, second = decoded_frames(decoder, after, room, 'prepared', record, checkpoint)
            require(header == new_header and [row[:-1] for row in first] == [row[:-1] for row in second],
                    'Prepared Dal Segno MPEG changed decoded presentation timing')
            changes = tuple(index for index, (a,b) in enumerate(zip(first, second, strict=True)) if a != b)
            left = record['first_frame']
            require(changes and all(left <= index < left + 7 for index in changes),
                    'Prepared Dal Segno MPEG changed pictures outside its qualified region or no pixels')
            return changes


def admit(plan, outputs, originals, extras, profile, scratch, checkpoint):
    claims = selected(plan, extras, profile)
    if not claims:
        return outputs, extras
    native = {row['name']: row for row in outputs}
    updated = {}
    for name, upload in claims.items():
        path = MOVIES + name
        baseline = native[path]
        record = SCOPE[name]
        require(all(baseline[key] == value for key,value in stock(record).items()),
                'Prepared Dal Segno MPEG would overwrite a newer native export', 'conflict')
        target = {key: upload[key] for key in ('size', 'sha256')}
        validate(originals[path], upload['source'], record, target, scratch, checkpoint)
        updated[path] = {**baseline, **target, 'path': upload['source'], 'dal_segno_prepared_mpeg': True}
    return ([updated.get(row['name'], row) for row in outputs],
            [row for row in extras if not row['path'].startswith(PREFIX)])


def write(profile, item, original, target, dest, checkpoint):
    path = item['name']
    name = path[len(MOVIES):]
    if not matches(profile) or item['path'] != path or not path.startswith(MOVIES) or name not in SCOPE:
        raise PatchError('invalid_outputs')
    record = SCOPE[name]
    if item['original'] != stock(record) or item['output']['size'] != record['size']:
        raise PatchError('source_changed')
    result = encode(original, target, dest, record['size'], record['ranges'], checkpoint or (lambda: None))
    if result['original_sha256'] != record['sha256'] or result['output_sha256'] != item['output']['sha256']:
        raise PatchError('source_changed')
    return result
