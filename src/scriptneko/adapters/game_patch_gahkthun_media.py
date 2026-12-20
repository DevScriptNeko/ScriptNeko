# SPDX-License-Identifier: GPL-3.0-only
"""Consume authorized MPEG picture ranges for the exact Gahkthun recipe."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_tokyo_babel_mpeg import tables, trace, trusted_tools
from .tokyo_mpeg_linear import compare_structure


PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-shell-mpeg', '1.2.0')
FONT_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-font-shell-mpeg', '1.3.0')
WAIT_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-wait-speaker-links', '1.4.0')
MIXED_MASK_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-transition-masks-wcg', '1.5.1')
PREFIX = 'scriptneko-gahkthun-mpeg'
CATALOG = Path(__file__).with_name('gahkthun_stock_media.json')
CHUNK = 1024**2


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


def catalog():
    return json.loads(CATALOG.read_bytes())['movies']


def declarations(plan, uploads):
    chosen = {}
    captured = {row['name']: row for row in plan['files'] if row['name'] == row['path']}
    for item in uploads:
        parent, _, slot = item['path'].partition('/')
        if parent.casefold() != PREFIX:
            continue
        films = catalog()
        name = 'mov/' + slot.removesuffix('.picture')
        require(parent == PREFIX and slot.endswith('.picture') and name in films and name not in chosen,
                'Select one prepared picture for each qualified Gahkthun movie')
        facts = films[name]
        row = captured.get(name, {})
        require((row.get('size'), row.get('sha256')) == (facts['size'], facts['source_sha256']),
                'The exact Gahkthun movie must be part of the project capture', 'lineage')
        require(item['size'] == facts['picture_bytes'], 'Prepared picture length differs from the pinned extent', 'limit')
        chosen[name] = item
    return chosen


def decoded_frames(tool, movie, output, checkpoint):
    args = ('-v', 'error', '-nostdin', '-xerror', '-err_detect', 'explode', '-protocol_whitelist', 'file',
            '-f', 'mpeg', '-threads', '2', '-copyts', '-i', movie, '-map', '0:v:0', '-an',
            '-fps_mode', 'passthrough', '-enc_time_base:v', 'demux', '-threads:v', '1', '-c:v', 'rawvideo',
            '-f', 'framehash', '-hash', 'sha256', '-')
    raw = trace(tool, args, output, checkpoint, maximum=2 * CHUNK)
    require(b'#tb 0: 1/90000' in raw and b'#dimensions 0: 1024x768' in raw,
            'Unexpected Gahkthun MPEG picture geometry or clock')
    rows = [tuple(item.strip() for item in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(all(len(row) == 6 and row[0] == b'0' and row[4] == b'1179648' and len(row[5]) == 64 for row in rows),
            'Malformed Gahkthun frame decode')
    return rows


def validate(stock, edited, facts, tools, scratch, checkpoint):
    decoder, probe = tools
    a_stream, a_format, a_packets = tables(probe, stock, scratch / 'stock-packets.json', checkpoint)
    b_stream, b_format, b_packets = tables(probe, edited, scratch / 'edit-packets.json', checkpoint)
    require(a_stream == b_stream and a_format == b_format and len(a_packets) == len(b_packets)
            and [record['codec_name'] for record in a_stream] == ['mpeg1video', 'mp2'],
            'Gahkthun MPEG stream layout changed')
    video_changes = 0
    for old, new in zip(a_packets, b_packets, strict=True):
        keys = old.keys() - {'data_hash'}
        require(old.keys() == new.keys() and all(old[key] == new[key] for key in keys),
                'Gahkthun MPEG packet positions or times changed')
        if old != new:
            require(old['stream_index'] == 0, 'Gahkthun MPEG audio was modified')
            video_changes += 1
    require(video_changes == 1, 'The prepared Gahkthun edit must change exactly one picture packet')
    first = decoded_frames(decoder, stock, scratch / 'stock-frames.txt', checkpoint)
    last = decoded_frames(decoder, edited, scratch / 'edit-frames.txt', checkpoint)
    require(len(first) == len(last) == facts['frames'], 'Gahkthun decoded frame count changed')
    changed = []
    for index, (old, new) in enumerate(zip(first, last, strict=True)):
        require(old[:-1] == new[:-1], 'Gahkthun frame clock changed')
        if old[-1] != new[-1]:
            changed.append(index)
    require(changed == [facts['frame']], 'The Gahkthun picture changed outside the qualified frame')


def rebuild(stock, picture, output, facts, checkpoint):
    with stock.open('rb') as original, output.open('x+b') as changed:
        expected = {'size': facts['size'], 'sha256': facts['source_sha256']}
        require(hash_stream(original, facts['size'], checkpoint) == expected,
                'The captured Gahkthun source changed', 'source_changed')
        original.seek(0)
        while chunk := original.read(CHUNK):
            checkpoint()
            changed.write(chunk)
        cursor = 0
        for start, end in facts['physical_picture_ranges']:
            width = end - start
            changed.seek(start)
            changed.write(picture[cursor:cursor + width])
            cursor += width
        require(cursor == len(picture), 'Invalid exact Gahkthun picture extent', 'lineage')
        changed.seek(0)
        compare_structure(original, changed, facts, checkpoint)
        changed.seek(0)
        return hash_stream(changed, facts['size'], checkpoint)


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, checkpoint):
    chosen = declarations(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    require((profile['profile_id'], profile['version']) in (PROFILE, FONT_PROFILE, WAIT_PROFILE, MIXED_MASK_PROFILE),
            'Choose the exact Gahkthun shell and prepared movie recipe', 'lineage')
    before = {row['name']: row for row in outputs}
    after = {}
    films = catalog()
    with TemporaryDirectory(dir=scratch, prefix='sn-gahkthun-prepared-') as directory, trusted_tools(checkpoint) as tools:
        for name, item in chosen.items():
            facts = films[name]
            old = before[name]
            require((old['size'], old['sha256']) == (facts['size'], facts['source_sha256']),
                    'Gahkthun prepared movie conflicts with the existing native export', 'conflict')
            source = Path(item['source'])
            with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as stream:
                expected = {key: item[key] for key in ('size', 'sha256')}
                require(hash_stream(stream, facts['picture_bytes'], checkpoint) == expected,
                        'Gahkthun prepared upload changed after sealing', 'upload_changed')
                stream.seek(0)
                picture = stream.read(facts['picture_bytes'])
            location = Path(directory) / Path(name).stem
            location.mkdir()
            edited = location / Path(name).name
            stock = Path(originals[name])
            with open_readonly(stock.parent, stock.name, prevent_changes=True, writable_parents=True):
                result = rebuild(stock, picture, edited, facts, checkpoint)
                validate(stock, edited, facts, tools, location, checkpoint)
            after[name] = {**old, 'path': edited, **result}
        reserved = {item['path'] for item in chosen.values()}
        yield [after.get(item['name'], item) for item in outputs], [item for item in extras if item['path'] not in reserved]
