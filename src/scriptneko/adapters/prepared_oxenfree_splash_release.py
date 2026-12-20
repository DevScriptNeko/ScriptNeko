# SPDX-License-Identifier: GPL-3.0-only
"""Validate and compose the exact OXENFREE startup VP8 using stock-relative transport."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import pack_into, unpack_from
from tempfile import TemporaryDirectory

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.reader import hash_stream

from . import game_patch_starnova_guard as webm
from .game_patch_cinderella_compact import checked_copy
from .game_patch_fault_one_media import tools
from .game_patch_webm import CLUSTER, EBML, SEGMENT, TRACKS, VOID, elements, unsigned


PROFILE = ('profile_oxenfree:windows-388880-desktop-locales-v7-splash', '1.7.0')
PREFIX = 'scriptneko-oxenfree-splash'
UPLOAD = PREFIX + '/NightSchoolIntro.webm'
ASSET = 'OXENFREE_Data/sharedassets0.assets'
TEXTURES = ASSET + '.resS'
VIDEO = 'OXENFREE_Data/sharedassets0.resource'
PINS = {
    ASSET: (21146200, '2b69be2c5acf25eb299c44427ee5aa2001a461dd7793d8c6e307e4b2e7c0c29a'),
    TEXTURES: (13331104, '035e999d82f79023e3b35db81ad5bd374bd4df2ff9c09a23e05ee94f2a6b2ae1'),
    VIDEO: (2393804, '42a5adbc2a9e366da3dab5c072be5b1e8e6a5ffc4b805d8153d5b1f06d71f760'),
}
CODEC = 'vn_unity_container:serialized'
CONFIG = {'variant': 'serialized-v17-v21-v22-windows-little-v1', 'unity_version': '6000.0.59f2'}
OBJECT = '0cf3ab5159ee68497045dd58ea928c80f676a9ac804fcdbdc8312b2fcca70959'
DECODER = 'SCRIPTNEKO_OXENFREE_TRUSTED_FFMPEG'
MAX_ASSET = 64 * 1024**2
MAX_VIDEO = PINS[VIDEO][0] // BLOCK * BLOCK


def selected(profile, plan, extras):
    rows = [row for row in extras if row['path'].split('/', 1)[0].casefold() == PREFIX]
    if not rows:
        return None
    webm.require(len(rows) == 1 and rows[0]['path'] == UPLOAD, 'Select the exact OXENFREE splash WebM path')
    webm.require((profile['profile_id'], profile['version']) == PROFILE, 'Select the exact OXENFREE splash recipe', 'lineage')
    captures = {row['name']: (row['size'], row['sha256']) for row in plan['files'] if row['name'] == row['path']}
    webm.require(all(captures.get(name) == expected for name, expected in PINS.items()),
                 'Capture the exact three-file OXENFREE splash source group', 'lineage')
    webm.require(0 < rows[0]['size'] <= MAX_VIDEO - 8, 'Prepared OXENFREE splash WebM exceeds its bound', 'limit')
    return rows[0]


def declaration(plan, files, profile_lookup):
    if not any(row['path'].split('/', 1)[0].casefold() == PREFIX for row in files):
        return None
    return selected(profile_lookup(), plan, files)


def vint_field(width, value):
    webm.require(1 <= width <= 8 and 0 <= value < (1 << (7 * width)) - 1, 'EBML size exceeds its field')
    return ((1 << (7 * width)) | value).to_bytes(width, 'big')


def padded_webm(upload):
    """Fill to a delta block boundary using a finite EBML Void with stable seek offsets."""
    size = len(upload)
    webm.require(0 < size <= MAX_VIDEO - 8, 'Prepared OXENFREE splash WebM exceeds its bound', 'limit')
    with BytesIO(upload) as body:
        try:
            header, segment = elements(body, 0, size, 2)
            kids = tuple(elements(body, segment.data_start, segment.end, 256))
            tracks, = [item for item in kids if item.key == TRACKS]
            lanes = tuple(elements(body, tracks.data_start, tracks.end, 3))
            video = lanes[0]
            entry = tuple(elements(body, video.data_start, video.end, 32))
            picture, = [item for item in entry if item.key == 0xE0]
            picture_fields = tuple(elements(body, picture.data_start, picture.end, 16))
            colors = [item for item in picture_fields if item.key == 0x55B0]
            if colors:
                color, = colors
                # libvpx's limited-range BT.470BG duplicate flag is absent in stock.
                # Replacing exactly this default markup retains all tracks and seek offsets.
                compiled = [(p.key, unsigned(body, p)) for p in elements(body, color.data_start, color.end, 2)]
                webm.require(compiled == [(0x55B1, 5), (0x55B9, 1)]
                             and all(not any(k.key == 0xBF for k in group) for group in (lanes, entry, picture_fields)),
                             'Prepared OXENFREE splash declares different color math or checksums')
                amount = color.end - color.start - 2
                upload = upload[:color.start] + bytes([VOID]) + vint_field(1, amount) + bytes(amount) + upload[color.end:]
        except ValueError as error:
            raise ValueError('Invalid finite splash WebM') from error
    webm.require(header.key == EBML and segment.key == SEGMENT and segment.end == size
                 and all(item.key != 0xBF for item in kids) and any(item.key == CLUSTER for item in kids),
                 'Unsupported EBML Segment extent or checksum')
    padding = (-size) % BLOCK
    if 0 < padding < 5:
        padding += BLOCK
    result_size = size + padding
    webm.require(result_size <= MAX_VIDEO, 'Padded splash WebM exceeds stock delta budget', 'limit')
    if not padding:
        return upload
    field = segment.start + 4
    width = segment.data_start - field
    return (upload[:field] + vint_field(width, result_size - segment.data_start) + upload[segment.data_start:]
            + bytes([VOID]) + vint_field(4, padding - 5) + bytes(padding - 5))


def validate(stock, prepared, scratch, check, decoders):
    for path in (stock, prepared):
        webm.matroska(path)
    before, after = [webm.probe(path, scratch, decoders, check,
                     ['-show_streams', '-show_format', '-show_chapters', '-show_packets'], maximum=1024**2)
                     for path in (stock, prepared)]
    format_keys = ('format_name', 'start_time', 'duration', 'nb_streams', 'nb_programs')
    webm.require(before['chapters'] == after['chapters'] == [] and before['format']['duration'] == '7.048000'
                 and webm.identity(before['format'], format_keys) == webm.identity(after['format'], format_keys),
                 'OXENFREE splash clip metadata or total clock changed')
    streams = before['streams']
    webm.require([(s['codec_type'], s['codec_name']) for s in streams] == [('video', 'vp8'), ('audio', 'vorbis')]
                 and len(after['streams']) == 2 and (streams[0]['width'], streams[0]['height']) == (1920, 1080),
                 'OXENFREE splash requires its native VP8 picture and Vorbis audio')
    for index, count in enumerate((210, 561)):
        stream_keys = ('index', 'codec_name', 'codec_type', 'time_base', 'start_pts', 'disposition')
        own = (('width', 'height', 'pix_fmt', 'sample_aspect_ratio', 'avg_frame_rate', 'field_order',
                'color_range', 'color_space', 'color_transfer', 'color_primaries') if index == 0
               else ('channels', 'sample_rate', 'channel_layout', 'extradata_size', 'extradata_hash'))
        webm.require(webm.identity(streams[index], stream_keys + own) == webm.identity(after['streams'][index], stream_keys + own)
                     and webm.tags(streams[index]) == webm.tags(after['streams'][index]),
                     'Prepared splash changes stock picture, sound or stream metadata')
        keys = ('pts', 'dts', 'duration', 'side_data_list') + (('data_hash', 'size', 'flags') if index else ())
        previous, current = ([webm.identity(p, keys) for p in json_['packets'] if p['stream_index'] == index]
                             for json_ in (before, after))
        webm.require(len(previous) == count and current == previous,
                     'Prepared splash changes stock packet clocks or encoded Vorbis bytes')
    original_frames, revised_frames = [webm.decoded(path, scratch, decoders, check, 3110400)
                                        for path in (stock, prepared)]
    webm.require(len(original_frames) == len(revised_frames) == 210
                 and [frame[0] for frame in original_frames] == [frame[0] for frame in revised_frames]
                 and any(a[-1] != b[-1] for a, b in zip(original_frames, revised_frames, strict=True)),
                 'The splash replacement did not decode at the stock clock with a picture edit')


def native_size_field(codec, stream):
    index = codec.inspect(stream, CONFIG)
    slots = [item.state for item in index.members if item.state.class_id == 329]
    webm.require(len(slots) == 1 and slots[0].path_id == 69 and slots[0].size == 194,
                 'The exact OXENFREE splash VideoClip is absent')
    offset = index.state.data_offset + slots[0].relative_offset
    return offset + 184, codec.read(stream, offset, 194)


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    choice = selected(profile, plan, extras)
    if choice is None:
        yield outputs, extras
        return
    native = {row['name']: row for row in outputs}
    webm.require(all(name in originals and name in native for name in PINS)
                 and (native[VIDEO]['size'], native[VIDEO]['sha256']) == PINS[VIDEO],
                 'Export exact original splash and texture sidecars before prepared merge', 'lineage')
    with (TemporaryDirectory(dir=scratch, prefix='sn-oxenfree-prepared-splash-') as folder,
          tools(check, decoder_env=DECODER, label='OXENFREE splash') as decoders,
          runtime.plugins.operation('vn_unity_container', invocation=_scope()) as provider):
        room = Path(folder)
        codec = provider.archive_codecs[CODEC]
        webm.require(codec.version == '1.0.0', 'Wrong reviewed Unity codec version', 'lineage')
        for name, (size, pin) in PINS.items():
            path = Path(originals[name])
            with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as stream:
                webm.require(hash_stream(stream, size, check) == {'size': size, 'sha256': pin},
                             'A captured OXENFREE splash input changed', 'source_changed')
        original_clip, upload, media, asset = (room / name for name in ('stock.webm', 'prepared.webm', 'padded.webm', 'assets'))
        checked_copy(originals[VIDEO], original_clip, dict(zip(('size', 'sha256'), PINS[VIDEO])), PINS[VIDEO][0], check)
        checked_copy(choice['source'], upload, {key: choice[key] for key in ('size', 'sha256')}, MAX_VIDEO, check,
                     code='upload_changed')
        webm.matroska(upload)
        changed = padded_webm(upload.read_bytes())
        media.write_bytes(changed)
        validate(original_clip, media, room, check, decoders)
        checked_copy(native[ASSET]['path'], asset, {key: native[ASSET][key] for key in ('size', 'sha256')}, MAX_ASSET, check)
        with asset.open('r+b') as edited:
            at, original = native_size_field(codec, edited)
            webm.require(sha256(original).hexdigest() == OBJECT and unpack_from('<QQ', original, 176) == (0, PINS[VIDEO][0]),
                         'Native texture export changed the original splash object', 'output_changed')
            body = bytearray(original)
            pack_into('<Q', body, 184, len(changed))
            edited.seek(at)
            edited.write(body[184:192])
            edited.flush()
            actual, reopened = native_size_field(codec, edited)
            webm.require(actual == at and reopened == body, 'Prepared splash VideoClip failed readback')
            edited.seek(0)
            after_asset = hash_stream(edited, MAX_ASSET, check)
        with media.open('rb') as result:
            meta = hash_stream(result, MAX_VIDEO, check)
        updated = {ASSET: dict(native[ASSET], path=asset, **after_asset),
                   VIDEO: dict(native[VIDEO], path=media, **meta,
                               residual_blocks=tuple((offset, offset) for offset in range(0, meta['size'], BLOCK)))}
        yield [updated.get(row['name'], row) for row in outputs], [row for row in extras if row['path'] != UPLOAD]
