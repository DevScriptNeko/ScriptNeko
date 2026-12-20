# SPDX-License-Identifier: GPL-3.0-only
"""Merge qualified Silver Case movies into a captured normal Unity export."""

from contextlib import ExitStack, contextmanager
from io import BytesIO
from os import environ
from pathlib import Path
from shutil import disk_usage
from struct import pack, unpack_from
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_sound_drop_core import verify_stream
from scriptneko.adapters.game_patch_starnova_guard import TOOLS
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .validate_prepared_movies import (
    ASSETS_PIN, ASYNC_PROFILE, EXTENDED_PROFILE, FILM2_ALIAS, FILM2_PROFILE, JAPANESE_PROFILE, MAX_OGG_BYTES, NEXT, PROFILE, RESOURCE, movie_descriptor, require, selection, validate,
)


NATIVE = {'variant': 'grasshopper-v15-541p4-resources-v1', 'unity_version': '5.4.1p4'}
PACKAGE = 'vn_unity_container:grasshopper-5x-native'
STOCK_BYTES = 1669901012
ASSET_LIMIT = STOCK_BYTES + 1024**3
DECODER_ENV = 'SCRIPTNEKO_SILVER_CASE_TRUSTED_FFMPEG'


@contextmanager
def decoder(check):
    ffmpeg = Path(environ.get(DECODER_ENV, ''))
    require(ffmpeg.is_absolute() and ffmpeg.name.casefold() == 'ffmpeg.exe',
            'Configure the approved Silver Case Ogg tools', 'decoder_unavailable')
    with ExitStack() as stack:
        for name, pin in TOOLS.items():
            try:
                binary = stack.enter_context(open_readonly(ffmpeg.parent, name, prevent_changes=True))
            except (ValueError, OSError) as error:
                raise GameAssetError('decoder_unavailable', 'Cannot open the approved Silver Case Ogg tools') from error
            require(hash_stream(binary, 128*1024**2, check)['sha256'] == pin,
                    'The configured Silver Case Ogg tools differ from the approved versions', 'decoder_unavailable')
        yield ffmpeg.with_name('ffprobe.exe')


def object_table(snapshot):
    lookup = {(record.state.class_id, record.state.path_id): record for record in snapshot.members}
    require(len(lookup) == len(snapshot.members), 'Ambiguous native Unity objects')
    return lookup


def read_record(codec, source, snapshot, record):
    return codec.read(source, snapshot.state.data_offset + record.state.relative_offset, record.size)


def split_movie(raw, expected_audio):
    require(len(raw) >= 28, 'Truncated Unity MovieTexture')
    name_size, = unpack_from('<I', raw)
    metadata = 4 + (name_size + 3) // 4 * 4
    require(0 < name_size <= 128 and metadata + 24 <= len(raw) and not any(raw[4 + name_size:metadata])
            and raw[metadata] in (0, 1) and not any(raw[metadata + 1:metadata + 4]),
            'Unity MovieTexture name or state differs')
    external, linked, bytes_ = unpack_from('<iqI', raw, metadata + 4)
    offset = metadata + 20
    require(external == 0 and linked == expected_audio and 0 < bytes_ <= MAX_OGG_BYTES
            and raw[offset + bytes_:] == bytes(-bytes_ % 4) + b'\x01\x00\x00\x00',
            'The Unity movie audio pointer or encoded extent differs')
    return raw[:offset - 4], raw[offset:offset + bytes_], raw[-4:]


def clip_replacement(codec, captures, indices, tables, alias, upload, directory, check, ffprobe):
    movie_id, audio_id, *_ = movie_descriptor(alias)
    source, edited = captures
    before, after = indices
    original, updated = tables
    movie, sound = (152, movie_id), (83, audio_id)
    require(movie in original and movie in updated and (not audio_id or sound in original and sound in updated),
            'Unity movie or its paired sound object is missing', 'lineage')
    stock = read_record(codec, source, before, original[movie])
    require(read_record(codec, edited, after, updated[movie]) == stock
            and (not audio_id or read_record(codec, edited, after, updated[sound])
                 == read_record(codec, source, before, original[sound])),
            'The ordinary Unity export changed the prepared movie or its sound object', 'conflict')
    prefix, media, suffix = split_movie(stock, audio_id)
    original_ogg, candidate_ogg = directory / 'stock.ogv', directory / 'approved.ogv'
    original_ogg.write_bytes(media)
    checked_copy(upload['source'], candidate_ogg, {key: upload[key] for key in ('size','sha256')},
                 MAX_OGG_BYTES, check, code='upload_changed')
    validate(original_ogg, candidate_ogg, alias, directory, check, ffprobe)
    approved = candidate_ogg.read_bytes()
    body = prefix + pack('<I', len(approved)) + approved + bytes(-len(approved) % 4) + suffix
    return updated[movie].key, BytesIO(body)


def verify_merge(codec, ordinary, snapshot, merged, chosen, check):
    after = codec.inspect(merged, NATIVE)
    require(after.state.data_offset == snapshot.state.data_offset, 'Unity native data offset changed')
    for old, new in zip(snapshot.members, after.members, strict=True):
        require(old.key == new.key and old.name == new.name, 'Unity object order or identity changed')
        if old.key in chosen:
            require(read_record(codec, merged, after, new) == chosen[old.key].getvalue(),
                    'A rebuilt Unity movie differs from the approved bytes')
        else:
            require(old == new and old.state == new.state, 'An unrelated Unity object changed')
    at = snapshot.state.data_offset
    remaining = snapshot.state.size - at
    for offset in range(0, remaining, 2*1024**2):
        check()
        length = min(2*1024**2, remaining - offset)
        require(codec.read(ordinary, at + offset, length) == codec.read(merged, at + offset, length),
                'The ordinary Unity export body was modified in place')


def merge(runtime, folder, original, exported, uploads, check, ffprobe):
    with ExitStack() as stack:
        paths = Path(original), Path(exported['path'])
        captures = [stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True,
                                                     writable_parents=True)) for path in paths]
        verify_stream(captures[0], STOCK_BYTES, {'size': STOCK_BYTES, 'sha256': ASSETS_PIN}, check,
                      'The captured Silver Case resources.assets changed')
        verify_stream(captures[1], ASSET_LIMIT, {key: exported[key] for key in ('size', 'sha256')}, check,
                      'The ordinary Silver Case resources.assets export changed')
        plugin = stack.enter_context(runtime.plugins.operation('vn_unity_container', invocation=_scope()))
        codec = plugin.package_codecs[PACKAGE].serialized
        snapshots = [codec.inspect(source, NATIVE) for source in captures]
        tables = [object_table(index) for index in snapshots]
        require(tables[0].keys() == tables[1].keys(), 'The ordinary Unity export added or removed native objects')
        replacements = {}
        for index, (alias, upload) in enumerate(uploads.items()):
            work = folder / f'movie-{index}'
            work.mkdir()
            key, data = clip_replacement(codec, captures, snapshots, tables, alias, upload, work, check, ffprobe)
            replacements[key] = data
            stack.callback(data.close)
        output = folder / 'resources.assets'
        with output.open('xb') as stream:
            codec.rebuild(captures[1], snapshots[1], replacements, stream, NATIVE)
        with output.open('rb') as merged:
            verify_merge(codec, captures[1], snapshots[1], merged, replacements, check)
            merged.seek(0)
            return dict(exported, path=output, **hash_stream(merged, ASSET_LIMIT, check))


@contextmanager
def prepare(runtime, profile, plan, native, originals, extras, scratch, check):
    uploads = selection(plan, extras, profile_lookup=lambda: profile)
    key = profile['profile_id'], profile['version']
    if key == FILM2_PROFILE:
        require(set(uploads) == {FILM2_ALIAS},
                'Add the prepared Film 2 OGV before exporting the scoped recipe', 'lineage')
    if not uploads:
        yield native, extras
        return
    require(key in (PROFILE, NEXT, JAPANESE_PROFILE, EXTENDED_PROFILE, ASYNC_PROFILE, FILM2_PROFILE),
            'Choose the exact Silver Case movie recipe before exporting', 'lineage')
    candidates = [entry for entry in native if entry['name'] == RESOURCE]
    require(len(candidates) == 1 and RESOURCE in originals,
            'Export the captured Silver Case resources.assets before adding prepared movies', 'lineage')
    exported, = candidates
    required = exported['size'] + 3 * sum(item['size'] for item in uploads.values()) + MAX_OGG_BYTES
    require(disk_usage(scratch).free >= required, 'Insufficient temporary disk space for the Silver Case movies', 'limit')
    with TemporaryDirectory(dir=scratch, prefix='sn-silver-movie-patch-') as directory, decoder(check) as ffprobe:
        merged = merge(runtime, Path(directory), originals[RESOURCE], exported, uploads, check, ffprobe)
        yield [merged if row['name'] == RESOURCE else row for row in native], [
            row for row in extras if row['path'] not in {item['path'] for item in uploads.values()}]


@contextmanager
def after_everlasting(previous, runtime, profile, plan, native, originals, extras, scratch, check):
    with previous(profile, plan, native, originals, extras, scratch, check) as (pending, remaining):
        with prepare(runtime, profile, plan, pending, originals, remaining, scratch, check) as updated:
            yield updated
