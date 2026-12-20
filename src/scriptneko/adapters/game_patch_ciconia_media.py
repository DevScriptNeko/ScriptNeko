# SPDX-License-Identifier: GPL-3.0-only
"""Admit one fixed-slot prepared movie in the exact Ciconia NSA edition."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_fault_one_media import tools
from .game_patch_sound_drop_core import require, verify_stream
from .game_patch_tokyo_babel_mpeg import tables, trace
from .tokyo_mpeg_linear import compare_structure


PROFILE = ('profile_ciconia_phase1_localization:four-source-bilingual-speakers-fixed-slot-mpeg-v4', '1.3.0')
ARCHIVE = 'arc2.nsa'
MEMBER = 'member-000233'
CONFIG = {'variant': 'nsa-stored-ordinal-byte-names-v1'}
PREFIX = 'scriptneko-ciconia'
UPLOAD = PREFIX + '/' + MEMBER + '.mpg'
DECODER_ENV = 'SCRIPTNEKO_CICONIA_TRUSTED_FFMPEG'
SOURCE = {'size': 349980968, 'sha256': 'cf045333c59ed47634c8a279cf08d02f04fc95e21aa28f5cf62aa84e7495d3fc'}
STOCK = {'size': 6236164, 'sha256': 'fd4071fab88f6cd31e74b0f991b6d439e1aa9fdcf44c4dc26b9ae0bb0cf4947f'}
MAX_ARCHIVE = 2 * 1024**3
BLOCK = 1024**2
PICTURE = {
    'size': STOCK['size'],
    'picture_last_header_byte_mask_f8': (198762,),
    'physical_picture_ranges': (
        (198755, 200704), (200734, 202752), (202782, 204800), (204830, 206848), (206878, 208896),
        (208926, 210944), (210974, 212992), (213022, 215040), (215070, 217088), (217118, 219136),
        (219166, 221184), (221214, 223232), (225310, 227328), (227358, 229376), (229406, 231424),
        (231454, 233472), (233502, 235520), (235550, 237568), (237598, 239065),
    ),
}


def select_upload(plan, extras, profile_lookup):
    selected = [row for row in extras if row['path'].split('/', 1)[0].casefold() == PREFIX]
    if not selected:
        return None
    require(len(selected) == 1 and selected[0]['path'] == UPLOAD, 'Use the exact Ciconia movie path', 'conflict')
    profile = profile_lookup()
    require((profile['profile_id'], profile['version']) == PROFILE, 'Select the exact Ciconia movie recipe', 'lineage')
    captured = [row for row in plan['files'] if row['name'] == row['path'] == ARCHIVE]
    require(len(captured) == 1 and all(captured[0][k] == v for k, v in SOURCE.items()),
            'Capture the exact original Ciconia NSA', 'lineage')
    require(selected[0]['size'] == STOCK['size'], 'Ciconia requires fixed-size MPEG data', 'limit')
    return selected[0]


def frames(decoder, media, out, check):
    args = ('-v', 'error', '-nostdin', '-err_detect', 'explode', '-xerror', '-protocol_whitelist', 'file',
            '-f', 'mpeg', '-threads', '2', '-copyts', '-i', media, '-map', '0:v:0', '-an',
            '-fps_mode', 'passthrough', '-enc_time_base:v', 'demux', '-threads:v', '1', '-c:v', 'rawvideo',
            '-f', 'framehash', '-hash', 'sha256', '-')
    raw = trace(decoder, args, out, check, maximum=128 * 1024)
    require(b'#tb 0: 1/90000' in raw and b'#dimensions 0: 1280x720' in raw,
            'Ciconia movie dimensions or clock changed')
    rows = [tuple(cell.strip() for cell in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(len(rows) == 150 and all(len(row) == 6 and row[0] == b'0' and row[4] == b'1382400'
            and len(row[5]) == 64 for row in rows), 'Unexpected decoded Ciconia frame shape')
    return rows


def validate(stock, prepared, room, decoders, check):
    with stock.open('rb') as before, prepared.open('rb') as after:
        compare_structure(before, after, PICTURE, check)
    decoder, probe = decoders
    streams, container, packets = tables(probe, stock, room / 'stock-packets.json', check)
    new_streams, new_container, new_packets = tables(probe, prepared, room / 'candidate-packets.json', check)
    require(streams == new_streams and container == new_container and [row['codec_name'] for row in streams]
            == ['mpeg1video', 'mp1'], 'Ciconia movie stream headers changed')
    require(len(packets) == len(new_packets) == 776 and sum(row['stream_index'] == 1 for row in packets) == 626,
            'Ciconia movie packet counts changed')
    changes = []
    for number, (old, new) in enumerate(zip(packets, new_packets, strict=True)):
        if old == new:
            continue
        require(old['stream_index'] == new['stream_index'] == 0 and all(
            key == 'data_hash' or new.get(key) == value for key, value in old.items()) and old.keys() == new.keys(),
            'Ciconia audio, clocks or packet extents changed')
        changes.append(number)
    require(changes == [18], 'Ciconia accepts only the verified video packet')
    before = frames(decoder, stock, room / 'stock-frames.txt', check)
    after = frames(decoder, prepared, room / 'candidate-frames.txt', check)
    require([row[:-1] for row in before] == [row[:-1] for row in after] and
            [n for n, (old, new) in enumerate(zip(before, after, strict=True)) if old != new] == [2],
            'Ciconia accepts only the verified non-reference frame')


def movie_to(codec, stream, index, path):
    with path.open('xb') as handler:
        codec.read_member(stream, index, MEMBER, handler, CONFIG)


def merge(codec, exported, index, prepared, target, check):
    with prepared.open('rb') as movie, target.open('xb') as output:
        codec.rebuild(exported, index, {MEMBER: movie}, output, CONFIG)
    with target.open('rb') as result:
        current = codec.inspect(result, CONFIG)
        original = index.member(MEMBER)
        edited = current.member(MEMBER)
        require(current.state.base == index.state.base and edited.state.offset == index.state.size
                and edited.size == original.size and current.state.size == index.state.size + original.size,
                'Unexpected Ciconia NSA movie extent')
        require(tuple(row for row in current.members if row.key != MEMBER) == tuple(
            row for row in index.members if row.key != MEMBER), 'Ciconia sibling entries changed')
        field = original.state.fields_at
        require(index.state.metadata[:field] == current.state.metadata[:field] and
                index.state.metadata[field+12:] == current.state.metadata[field+12:], 'Ciconia NSA metadata changed')
        exported.seek(index.state.base)
        result.seek(index.state.base)
        remaining = index.state.size - index.state.base
        while remaining:
            check()
            length = min(remaining, BLOCK)
            require(result.read(length) == exported.read(length), 'Ciconia export payload changed during movie merge')
            remaining -= length
        with prepared.open('rb') as movie:
            for remaining in range(0, original.size, BLOCK):
                check()
                length = min(BLOCK, original.size - remaining)
                require(result.read(length) == movie.read(length), 'Ciconia movie payload could not be read back')
        result.seek(0)
        return hash_stream(result, MAX_ARCHIVE, check)


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = select_upload(plan, extras, lambda: profile)
    if chosen is None:
        yield outputs, extras
        return
    native = [row for row in outputs if row['name'] == ARCHIVE]
    require(len(native) == 1 and ARCHIVE in originals, 'Prepare the captured Ciconia source archive', 'conflict')
    row, = native
    require(SOURCE['size'] <= row['size'] <= MAX_ARCHIVE - STOCK['size'], 'Ciconia output exceeds its agreed size', 'limit')
    require(disk_usage(scratch).free >= row['size'] + 3*STOCK['size'] + 128*BLOCK,
            'Insufficient temporary space for Ciconia media', 'limit')
    with (TemporaryDirectory(dir=scratch, prefix='sn-ciconia-media-') as directory, ExitStack() as stack,
          tools(check, decoder_env=DECODER_ENV, label='Ciconia') as decoders,
          runtime.plugins.operation('vn_ponscripter', invocation=_scope()) as provider):
        codec = provider.archive_codecs['vn_ponscripter:nsa-stored-ordinal']
        room = Path(directory)
        source_path, export_path = Path(originals[ARCHIVE]), Path(row['path'])
        source, exported = (stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True,
                        writable_parents=True)) for path in (source_path, export_path))
        verify_stream(source, SOURCE['size'], SOURCE, check, 'Captured Ciconia source archive changed')
        verify_stream(exported, MAX_ARCHIVE, {key: row[key] for key in ('size', 'sha256')}, check,
                      'Ciconia export archive changed')
        original_index, export_index = (codec.inspect(stream, CONFIG) for stream in (source, exported))
        require([(entry.key, entry.name) for entry in original_index.members] == [(entry.key, entry.name)
                for entry in export_index.members], 'Ciconia export member identities changed')
        stock, previous, prepared = (room / name for name in ('stock.mpg', 'exported.mpg', 'prepared.mpg'))
        for stream, index, path in ((source, original_index, stock), (exported, export_index, previous)):
            movie_to(codec, stream, index, path)
            with path.open('rb') as media:
                verify_stream(media, STOCK['size'], STOCK, check, 'Captured Ciconia movie baseline changed')
        checked_copy(chosen['source'], prepared, {key: chosen[key] for key in ('size', 'sha256')}, STOCK['size'],
                     check, code='upload_changed')
        validate(stock, prepared, room, decoders, check)
        carrier = room / ARCHIVE
        merged = merge(codec, exported, export_index, prepared, carrier, check)
        updated = [dict(entry, path=carrier, **merged) if entry['name'] == ARCHIVE else entry for entry in outputs]
        yield updated, [entry for entry in extras if entry['path'] != UPLOAD]


@contextmanager
def prepare_after(previous, previous_hook, runtime, profile, plan, outputs, originals, extras, scratch, check):
    with previous(previous_hook, runtime, profile, plan, outputs, originals, extras, scratch, check) as pending:
        native, remaining = pending
        with prepare(runtime, profile, plan, native, originals, remaining, scratch, check) as result:
            yield result
