# SPDX-License-Identifier: GPL-3.0-only
"""Verify authored local Nightshade stock replacements before release packing."""
from contextlib import ExitStack, contextmanager
from hashlib import file_digest, sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_patches.nightshade_author_pe import EXE, QUIT_PROFILE, SHELL_PROFILE, STATIC_LABEL_PROFILE, STOCK, SUPPORTED_PROFILES, edit
from scriptneko.game_patches.nightshade_polish_wire import TO_WIRE
from scriptneko.sdk import GameAssetError
from .game_patch_cinderella_compact import checked_copy, evidence
from .game_patch_root_letter_wmv import packet_trace, trace, trusted_tool
from .game_patch_seven_days_guard import decoded_presentation_clock, playback, split
from .nightshade_rmd_stock import RMD


PREFIX = 'scriptneko-nightshade'
LABELS = PREFIX + '/windows-labels.json'
UPLOAD = {PREFIX + '/rmd/' + name.rsplit('/', 1)[1]: name for name in RMD}
MAX_MOVIE = 256 * 1024**2
FONT = 'AdvData/GRP/font0.img'
FONT_PIN = 'c8c1e62f68d85a63545013cca306b47a7e9759fed7cb44f6c9b287fde5c0aba2'
FALLBACK = '0d2ba89d0d023eae186eb074045900be1cac352c81e8066a6a5edf126af82e2a'
CELL_BYTES = 578
TOOLS = (
    ('SCRIPTNEKO_NIGHTSHADE_FFPROBE', '54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c'),
    ('SCRIPTNEKO_NIGHTSHADE_FFMPEG', '1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'),
)


def require(test, message, code='invalid'):
    if not test:
        raise GameAssetError(code, message)


def declarations(plan, extras):
    pins = {row['name']: evidence(row) for row in plan['files'] if row['name'] == row['path']}
    chosen = {}
    for row in extras:
        tag = row['path']
        if tag.split('/', 1)[0].casefold() != PREFIX:
            continue
        name, stock, limit = (EXE, STOCK, 4096) if tag == LABELS else (
            UPLOAD.get(tag), RMD.get(UPLOAD.get(tag)), MAX_MOVIE)
        require(name is not None and name not in chosen, 'Select unique Nightshade author paths', 'conflict')
        require(0 < row['size'] <= limit, 'The submitted Nightshade file exceeds its limit', 'limit')
        require(pins.get(name) == stock, 'Capture the exact stock Nightshade source', 'lineage')
        chosen[name] = row
    return chosen


def character_slot(pair):
    lead, trail = pair
    return (lead - (0x81 if lead <= 0x9f else 0xc1)) * 188 + trail - (0x40 if trail < 0x7f else 0x41)


def validate_glyph_partners(runtime, profile, outputs, originals, check):
    present = set()
    source_by_name = {row['name']: row for row in profile['sources']}
    for row in outputs:
        check()
        name = row['name']
        if not name.lower().endswith('.mes'):
            continue
        rule, = source_by_name[name]['rules']
        codec = rule['codec']
        require(codec['codec_id'].endswith(('-choices-pl', '-menu-pl')),
                'The Nightshade MES recipe changed', 'lineage')
        config = codec['config']
        # Native export pins and reopens every published MES. Scan the validated
        # result even when no prepared media or PE edits are requested.
        require(row['size'] <= 8 * 1024**2, 'Nightshade MES size exceeds its native bounds', 'limit')
        adapter = runtime.templates.registry.get(codec['codec_id'])
        document = adapter.parse(row['path'].read_bytes(), config)
        for unit in document.units:
            present.update(set(unit.source) & TO_WIRE.keys())
    font = next((row for row in outputs if row['name'] == FONT), None)
    required = {character_slot(TO_WIRE[char]) for char in present}
    if font is None:
        require(not required, 'Capture and edit the paired Nightshade glyph atlas', 'glyph_pair')
        return
    require(FONT in originals and sha256(originals[FONT].read_bytes()).hexdigest() == FONT_PIN,
            'The stock Nightshade atlas has changed', 'lineage')
    original, target = originals[FONT].read_bytes(), font['path'].read_bytes()
    slots = set()
    for pair in TO_WIRE.values():
        slot = character_slot(pair)
        start = slot * CELL_BYTES
        before, after = original[start:start + CELL_BYTES], target[start:start + CELL_BYTES]
        require(sha256(before).hexdigest() == FALLBACK and len(after) == CELL_BYTES,
                'The Nightshade reserved glyph slot baseline changed', 'lineage')
        if before != after:
            require(any(after), 'The reserved Nightshade glyph must contain ink', 'glyph_pair')
            slots.add(slot)
    require(slots == required, 'Export one authored Nightshade glyph for each private character in the scripts', 'glyph_pair')


def strict_labels(raw):
    def unique(pairs):
        value = {}
        for key, text in pairs:
            if key in value:
                raise ValueError('duplicate')
            value[key] = text
        return value

    try:
        return json.loads(raw.decode('utf8', 'strict'), object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise GameAssetError('invalid', 'Supply a unique-key UTF-8 Nightshade label object') from error


def aspect_ratio(probe, movie, output, check):
    args = ('-v', 'error', '-protocol_whitelist', 'file', '-f', 'asf', '-select_streams', 'v:0',
            '-show_entries', 'stream=sample_aspect_ratio', '-of', 'json', '-i', movie)
    try:
        stream, = json.loads(trace(probe, args, output, check))['streams']
        return stream.get('sample_aspect_ratio') or '1:1'
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise GameAssetError('invalid', 'Nightshade ASF display aspect is malformed') from error


def movie_guard(stock, prepared, root, tools, check):
    duration = playback(stock)
    require(0 < duration < 260 * 10_000_000 and playback(prepared) == duration, 'Nightshade ASF duration changed')
    probe, decoder = tools
    a, before = split(*packet_trace(probe, stock, root / 'old.json', check))
    b, after = split(*packet_trace(probe, prepared, root / 'new.json', check))
    video = ('codec_name', 'codec_tag_string', 'width', 'height', 'pix_fmt', 'start_pts', 'time_base')
    audio = ('codec_name', 'codec_tag_string', 'sample_rate', 'channels', 'channel_layout',
             'start_pts', 'time_base', 'extradata_hash')
    require(a['video']['codec_name'] in {'wmv2', 'wmv3'} and all(a['video'].get(key) == b['video'].get(key) for key in video)
            and aspect_ratio(probe, stock, root / 'old-aspect.json', check)
            == aspect_ratio(probe, prepared, root / 'new-aspect.json', check),
            'Nightshade ASF video layout changed')
    require(a['audio']['codec_name'] in {'wmav2', 'wmapro'} and all(a['audio'].get(key) == b['audio'].get(key) for key in audio)
            and before['audio'] == after['audio'], 'Nightshade ASF audio changed')
    clocks = lambda rows: [(row.get('pts'), row.get('dts')) for row in rows]
    stamps = clocks(before['video'])
    require(0 < len(stamps) <= 6000 and stamps == clocks(after['video'])
            and all(type(pts) is int and pts == dts for pts, dts in stamps),
            'Nightshade ASF packet clocks changed')
    require(any(left.get('data_hash') != right.get('data_hash')
                for left, right in zip(before['video'], after['video'], strict=True)),
            'There are no edited Nightshade picture packets')
    require(decoded_presentation_clock(decoder, prepared, root / 'decode.log', check) == [pts for pts, _ in stamps],
            'Nightshade decoded frame clock changed')


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = declarations(plan, extras)
    identity = (profile['profile_id'], profile['version'])
    selected = identity in SUPPORTED_PROFILES
    require(not chosen or selected, 'Select the guarded Nightshade author recipe', 'lineage')
    if selected:
        reserved = {name.casefold() for name in (EXE, *RMD)}
        require(not any(row['path'].casefold() in reserved for row in extras),
                'Use the guarded Nightshade author inputs for native sources', 'conflict')
        validate_glyph_partners(runtime, profile, outputs, originals, check)
    if not chosen:
        yield outputs, extras
        return
    available = {row['name']: row for row in outputs}
    stocks = RMD | {EXE: STOCK}
    shell_profile = identity in (SHELL_PROFILE, STATIC_LABEL_PROFILE)
    require(all(name in originals and name in available and (evidence(available[name]) == stocks[name]
                or name == EXE and shell_profile) for name in chosen),
            'The prepared Nightshade source conflicts with the normal native export', 'conflict')
    with TemporaryDirectory(dir=scratch, prefix='sn-nightshade-author-') as folder, ExitStack() as stack:
        root = Path(folder)
        tools = tuple(stack.enter_context(trusted_tool(spec, check)) for spec in TOOLS) if chosen.keys() - {EXE} else ()
        changed = {}
        for index, (name, upload) in enumerate(chosen.items()):
            check()
            room = root / str(index)
            room.mkdir()
            original, target = room / 'stock.bin', room / 'localized.bin'
            checked_copy(originals[name], original, stocks[name], stocks[name]['size'], check, code='source_changed')
            if name == EXE:
                labels = room / 'labels.json'
                checked_copy(upload['source'], labels, evidence(upload), 4096, check, code='upload_changed')
                shell_export = None
                if shell_profile:
                    exported = room / 'exported-shell.bin'
                    normal = available[name]
                    checked_copy(normal['path'], exported, evidence(normal), STOCK['size'], check, code='output_changed')
                    shell_export = exported.read_bytes()
                target.write_bytes(edit(original.read_bytes(), strict_labels(labels.read_bytes()),
                                        quit_prompt=identity == QUIT_PROFILE or shell_profile, shell_export=shell_export,
                                        extended_labels=identity == STATIC_LABEL_PROFILE))
            else:
                checked_copy(upload['source'], target, evidence(upload), MAX_MOVIE, check, code='upload_changed')
                movie_guard(original, target, room, tools, check)
            original.unlink()
            with target.open('rb') as stream:
                content = file_digest(stream, 'sha256').hexdigest()
            changed[name] = dict(available[name], path=target, size=target.stat().st_size, sha256=content)
        consumed = {row['path'] for row in chosen.values()}
        yield [changed.get(row['name'], row) for row in outputs], [row for row in extras if row['path'] not in consumed]


@contextmanager
def prepare_after(existing, runtime, prior, before, previous, profile, plan, outputs, originals, extras, scratch, check):
    with existing(runtime, prior, before, previous, profile, plan, outputs, originals, extras, scratch, check) as (base, remaining):
        with prepare(runtime, profile, plan, base, originals, remaining, scratch, check) as final:
            yield final
