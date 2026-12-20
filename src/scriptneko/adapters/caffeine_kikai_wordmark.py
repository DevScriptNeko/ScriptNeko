# SPDX-License-Identifier: GPL-3.0-only
"""Admit the Kikai VP8 wordmark window without changing its carrier siblings."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from . import caffeine_opaque_vp9 as vp9
from . import trails_vp9_splice as splice
from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trace, trusted_tools
from .trails_vp9_media import require
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-kikai-wordmark', '1.13.0')
PREFIX = 'scriptneko-caffeine-kikai'
UPLOAD = PREFIX + '/wordmark.webm'
MEMBER = 'images/animation/kikai.webm'
PIN = '1cbddc3e76a7f3191712018ecc34c4d5bbf5f8c6bfd17d0c8be202fd1eb86852'
MAX_CLIP = 16 * 1024**2
MAX_CARRIER = 640 * 1024**2
START, STOP, COUNT = 45, 168, 172
MASK = 'drawbox=x=752:y=304:w=416:h=544:color=black:t=fill:replace=1'


def selection(plan, uploads, lookup):
    selected = [row for row in uploads if row['path'].partition('/')[0].casefold() == PREFIX]
    if not selected:
        return {}
    clips = vp9.slot()
    identity = lookup()
    require((canonical_profile_id(identity['profile_id']), identity['version']) == PROFILE,
            'Select the exact Caffeine Kikai wordmark profile', 'lineage')
    require(len(selected) == 1 and selected[0]['path'] == UPLOAD and 0 < selected[0]['size'] <= MAX_CLIP,
            'Choose the exact qualified Kikai WebM upload')
    stock = {row['name']: row for row in plan['files'] if row['name'] == row['path']}
    require(stock.get(vp9.ARCHIVE, {}).get('sha256') == clips['source_rpa_sha256']
            and stock[vp9.ARCHIVE]['size'] == clips['source_archive_bytes']
            and stock.get(vp9.SCRIPTS, {}).get('sha256') == clips['script_sha256'],
            'Capture the exact Caffeine script and video originals', 'lineage')
    return {MEMBER: selected[0]}


def describe(probe, source, log, check):
    fields = ('stream=index,codec_name,width,height,pix_fmt,r_frame_rate,time_base'
              ':packet=stream_index,pts,dts,duration,flags,pos,size,data_hash:format=duration')
    arguments = ('-v', 'error', '-protocol_whitelist', 'file', '-f', 'webm', '-show_data_hash', 'sha256',
                 '-show_entries', fields, '-of', 'json', source)
    return json.loads(trace(probe, arguments, log, check, maximum=1024**2))


def pictures(decoder, source, log, check, *, outside=False):
    pre = ('-v', 'error', '-nostdin', '-xerror', '-err_detect', 'explode', '-protocol_whitelist', 'file',
           '-f', 'webm', '-threads', '2', '-copyts', '-i', source, '-map', '0:v:0', '-an')
    filt = ('-vf', MASK) if outside else ()
    post = ('-fps_mode', 'passthrough', '-enc_time_base:v', 'demux', '-pix_fmt', 'yuv420p', '-threads:v', '1',
            '-c:v', 'rawvideo', '-f', 'framehash', '-hash', 'sha256', '-')
    data = trace(decoder, (*pre, *filt, *post), log, check, maximum=128*1024)
    require(b'#dimensions 0: 1920x1080' in data and b'#tb 0: 1/1000' in data,
            'Kikai native frame geometry or time base changed')
    rows = [tuple(field.strip() for field in line.split(b',')) for line in data.splitlines() if not line.startswith(b'#')]
    require(len(rows) == COUNT and all(len(row) == 6 and row[4] == b'3110400' and len(row[5]) == 64 for row in rows),
            'Unexpected Kikai decoded frame layout')
    return rows


def packet_bytes(data, row):
    start, count = int(row['pos']), int(row['size'])
    # The exact witnessed layout is a one-byte track with a signed timecode
    # and a flags byte before the VP8 access unit.
    payload = start + 4
    require(0 <= start < payload <= len(data)-count, 'Kikai packet escapes its container')
    body = data[payload:payload+count]
    require('SHA256:' + sha256(body).hexdigest() == row['data_hash'], 'Kikai packet fingerprint differs from its extent')
    return body


def verify(original, revised, tools, room, check):
    decoder, probe = tools
    a = describe(probe, original, room/'before.json', check)
    b = describe(probe, revised, room/'after.json', check)
    require(a['streams'] == b['streams'] and a['format'] == b['format']
            and [lane['codec_name'] for lane in a['streams']] == ['vp8', 'vorbis']
            and (a['streams'][0]['width'], a['streams'][0]['height']) == (1920, 1080),
            'Kikai track layout or duration changed')
    fields = ('stream_index', 'pts', 'dts', 'duration', 'flags')
    before, after = [], []
    audio = 0
    require(len(a['packets']) == len(b['packets']), 'Kikai packet count changed')
    for left, right in zip(a['packets'], b['packets'], strict=True):
        check()
        require(tuple(left.get(key) for key in fields) == tuple(right.get(key) for key in fields),
                'Kikai packet times or flags changed')
        if left['stream_index'] == 0:
            before.append(left)
            after.append(right)
        else:
            require(left['data_hash'] == right['data_hash'] and left['size'] == right['size'], 'Kikai audio packet changed')
            audio += 1
    require(audio == 370 and len(before) == COUNT and [i for i, row in enumerate(before) if 'K' in row['flags']]
            == list(range(0, COUNT, 2)), 'Kikai changed its stock GOP structure')
    require(all(left['data_hash'] == right['data_hash'] for left, right in
                zip(before[:START]+before[STOP:], after[:START]+after[STOP:], strict=True)),
            'Kikai changed a packet outside the wordmark interval')
    base, target = original.read_bytes(), revised.read_bytes()
    replacement = [packet_bytes(target, row) for row in after[START:STOP]]
    require(all((body[0] & 1) == frame % 2 and body[0] & 0x10 for frame, body in enumerate(replacement, START)),
            'Kikai prepared VP8 frame type differs from its native slot')
    output, alignment = BytesIO(), []
    splice.replace(base, before[START:STOP], replacement, output, alignment=alignment)
    require(output.getvalue() == target, 'Kikai edit changed protected WebM metadata or block bytes')
    old = pictures(decoder, original, room/'before.frames', check)
    new = pictures(decoder, revised, room/'after.frames', check)
    require([row[:-1] for row in old] == [row[:-1] for row in new]
            and old[:START] == new[:START] and old[STOP:] == new[STOP:]
            and all(x != y for x,y in zip(old[START:STOP], new[START:STOP], strict=True)),
            'Prepared Kikai edits changed native timing or an out-of-window frame')
    require(pictures(decoder, original, room/'before.masked', check, outside=True)
            == pictures(decoder, revised, room/'after.masked', check, outside=True),
            'A decoded Kikai pixel outside the full logo card changed')
    return [(first+delta, first, stop-first) for first,stop,delta in alignment
            if base[first+delta:stop+delta] == target[first:stop]]


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selection(plan, extras, lambda: profile)
    if not chosen:
        yield outputs, extras
        return
    stock = vp9.slot()
    upload = chosen[MEMBER]
    base, = [row for row in outputs if row['name'] == vp9.ARCHIVE]
    original = Path(originals[vp9.ARCHIVE])
    working = Path(base['path'])
    codec = runtime.game_assets.get_archive_codec(vp9.RPA_ID, '1.0.0')
    with TemporaryDirectory(dir=scratch, prefix='sn-caffeine-kikai-admission-') as folder, ExitStack() as stack:
        room = Path(folder)
        tools = stack.enter_context(trusted_tools(check))
        a = stack.enter_context(open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True))
        b = stack.enter_context(open_readonly(working.parent, working.name, prevent_changes=True, writable_parents=True))
        orig_size = stock['source_archive_bytes']
        require(hash_stream(a, MAX_CARRIER, check) == {'size': orig_size, 'sha256': stock['source_rpa_sha256']}
                and hash_stream(b, MAX_CARRIER, check) == {'size': base['size'], 'sha256': base['sha256']},
                'The captured Caffeine native video archive changed', 'source_changed')
        pristine, current = [codec.inspect(stream, vp9.RPA_CONFIG) for stream in (a,b)]
        old_member, current_member = [next(item for item in book.members if item.name == MEMBER) for book in (pristine,current)]
        require(old_member.state.offset == current_member.state.offset and old_member.size == current_member.size,
                'Another prepared route already changed Kikai', 'conflict')
        raw, prepared = room/'original.webm', room/'prepared.webm'
        with raw.open('xb') as output:
            codec.read_member(b, current, current_member.key, output, vp9.RPA_CONFIG)
        require(sha256(raw.read_bytes()).hexdigest() == PIN, 'Captured Kikai stock member changed', 'source_changed')
        checked_copy(upload['source'], prepared, {key: upload[key] for key in ('size','sha256')}, MAX_CLIP, check)
        matching = verify(raw, prepared, tools, room, check)
        final = room/'video.rpa'
        with final.open('xb') as output, prepared.open('rb') as edited:
            codec.rebuild(b, current, {current_member.key: edited}, output, vp9.RPA_CONFIG)
        with final.open('rb') as output:
            new = codec.inspect(output, vp9.RPA_CONFIG)
            selected = next(item for item in new.members if item.name == MEMBER)
            require(selected.state.offset >= orig_size and selected.size == upload['size']
                    and all(x == y for x,y in zip(current.members,new.members,strict=True) if x.name != MEMBER),
                    'Caffeine video rebuild altered other native entries')
            output.seek(0)
            evidence = hash_stream(output, MAX_CARRIER, check)
        copies = ((34, 34, orig_size-34), *[(old_member.state.offset + first, selected.state.offset + dest, count)
                    for first,dest,count in matching])
        updated = dict(base, **evidence, path=final, caffeine_kikai_copy_ranges=copies)
        yield [updated if row['name'] == vp9.ARCHIVE else row for row in outputs], [
            row for row in extras if row['path'] != UPLOAD]
