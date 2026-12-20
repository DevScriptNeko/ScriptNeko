# SPDX-License-Identifier: GPL-3.0-only
"""Verify one exact Fureraba prepared opening credit window against local stock."""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.dal_segno_prepared import compare_streams, decoded_frames, structure
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_root_letter_wmv import trusted_tool
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import TOOLS as MPEG_TOOLS, tables
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import arc20_stock_delta, delta_shifted_xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_fureraba_localization:windows-steam-822760-prepared-music-credit', '1.12.0')
COMBINED_PROFILE = ('profile_fureraba_localization:windows-steam-822760-prepared-three-opening-captions', '1.16.0')
INITIAL_TITLE_PROFILE = ('profile_fureraba_localization:windows-steam-822760-prepared-initial-title-and-three-captions', '1.18.0')
ARC = 'Archive/data02900.arc'
MEMBER = 'friendtolover.mpg'
PREFIX = 'scriptneko-fureraba-prepared'
UPLOAD = f'{PREFIX}/{MEMBER}'
FIELD = 'fureraba_verified_music_credit'
OFFSET = 144
SCOPED_BYTES = Path(__file__).with_name('fureraba_credit_scope.json').read_bytes()
if sha256(SCOPED_BYTES).hexdigest() != 'b4351a30ae225082e176942627d9ba9d2de8ab7de70f777eaffb38f812638644':
    raise ValueError('Fureraba prepared music credit stock proof differs from verified scope')
SCOPE = json.loads(SCOPED_BYTES)
COMBINED_BYTES = Path(__file__).with_name('fureraba_opening_three_window_scope.json').read_bytes()
if sha256(COMBINED_BYTES).hexdigest() != 'ad961bc47e132e407b6e1c51728414babeb4f42d5d4401cc474dcbb4e7f377e5':
    raise ValueError('Fureraba two-window scope differs from its verified edition')
COMBINED = json.loads(COMBINED_BYTES)


INITIAL_TITLE_BYTES = Path(__file__).with_name('fureraba_opening_initial_title_and_three_window_scope.json').read_bytes()
if sha256(INITIAL_TITLE_BYTES).hexdigest() != '79fc3432dd2b7bde9b417315c1fec5d66d3ba416eb2ef5e87e641fe9920fbaa2':
    raise ValueError('Fureraba initial title scope differs from its verified edition')
INITIAL_TITLE = json.loads(INITIAL_TITLE_BYTES)


PICTURE_SCOPES = {PROFILE: SCOPE, COMBINED_PROFILE: COMBINED, INITIAL_TITLE_PROFILE: INITIAL_TITLE}


def picture_scope(profile):
    return PICTURE_SCOPES.get((profile.get('profile_id'), profile.get('version')), SCOPE)


STOCK = {'size': SCOPE['archive_size'], 'sha256': SCOPE['archive_sha256']}
RESULT_SIZE = STOCK['size'] + SCOPE['size']
CONFIG = {'variant': 'arc20-raw-v1', 'name_encoding': 'cp932'}
TOOLS = (('SCRIPTNEKO_FURERABA_FFMPEG', MPEG_TOOLS['ffmpeg.exe']),
         ('SCRIPTNEKO_FURERABA_FFPROBE', MPEG_TOOLS['ffprobe.exe']))


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code, message)


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) in PICTURE_SCOPES


def selection(plan, extras, profile):
    tagged = [row for row in extras if row['path'].split('/', 1)[0].casefold() == PREFIX]
    if not tagged:
        return None
    require(len(tagged) == 1 and tagged[0]['path'] == UPLOAD and len(extras) == 1,
            'Supply exactly one prepared Fureraba music-credit movie', 'conflict')
    require(matches(profile()), 'Choose the exact optional Fureraba credit recipe', 'lineage')
    captured = [row for row in plan['files'] if row['name'] == row['path'] == ARC]
    require(len(captured) == 1 and all(captured[0].get(key) == value for key, value in STOCK.items()),
            'Capture the exact Fureraba opening archive before preparing credits', 'lineage')
    require(tagged[0]['size'] == SCOPE['size'], 'Prepared Fureraba MPEG must match the stock size', 'limit')
    return tagged[0]


def validate(baseline, target, room, check, scope):
    with baseline.open('rb') as original, target.open('rb') as revised:
        structure(original, revised, scope, check)
    with ExitStack() as stack:
        decoder, probe = [stack.enter_context(trusted_tool(spec, check)) for spec in TOOLS]
        compare_streams(tables(probe, baseline, room / 'stock.packets', check),
                        tables(probe, target, room / 'prepared.packets', check))
        stock_header, stock_rows = decoded_frames(decoder, baseline, room, 'stock', scope, check)
        next_header, next_rows = decoded_frames(decoder, target, room, 'prepared', scope, check)
    require(stock_header == next_header and [row[:-1] for row in stock_rows] == [row[:-1] for row in next_rows],
            'Prepared Fureraba credits changed the presentation clock')
    windows = scope.get('disjoint_frames_half_open', [scope['frames_half_open']])
    changed = [i for i, (a, b) in enumerate(zip(stock_rows, next_rows, strict=True)) if a[-1] != b[-1]]
    require(all(any(first <= n < end for first, end in windows) for n in changed),
            'Prepared Fureraba credits changed a picture outside the verified coding dependency window')
    require(all(any(first <= n < end for n in changed) for first, end in windows),
            'Prepared Fureraba movie lacks a change in one or more declared credit windows')


@contextmanager
def ready(runtime, profile, plan, outputs, originals, extras, scratch, check):
    upload = selection(plan, extras, lambda: profile)
    if not matches(profile):
        yield outputs, extras
        return
    require(upload is not None, 'Add a prepared MPEG for the Fureraba music-credit recipe')
    final = [row for row in outputs if row['name'] == ARC]
    require(len(final) == 1 and all(final[0][key] == value for key, value in STOCK.items()),
            'The Fureraba movie conflicts with another native export', 'conflict')
    require(all(any(row['name'] == pinned['name'] and row['size'] == pinned['size'] and row['sha256'] == pinned['sha256']
                    for pinned in plan['files']) for row in outputs), 'This prepared option supports changing the opening archive only')
    stock, = (Path(path) for name, path in originals.items() if name == ARC)
    with TemporaryDirectory(prefix='sn-fureraba-prepared-credit-', dir=scratch) as workdir, ExitStack() as stack:
        room = Path(workdir)
        stock_handle = stack.enter_context(open_readonly(stock.parent, stock.name, prevent_changes=True, writable_parents=True))
        require(hash_stream(stock_handle, STOCK['size'], check) == STOCK, 'Fureraba stock archive changed', 'source_changed')
        plugin = stack.enter_context(runtime.plugins.operation('vn_bgi', invocation=_scope()))
        codec = plugin.archive_codecs['vn_bgi:arc20']
        index = codec.inspect(stock_handle, CONFIG)
        member, = index.members
        require(member.name == MEMBER and member.size == SCOPE['size'] and member.state.offset == OFFSET,
                'Fureraba archive member differs from its pinned movie')
        before, after = room / 'stock.mpg', room / 'prepared.mpg'
        with before.open('xb') as original_movie:
            codec.read_member(stock_handle, index, member.key, original_movie, CONFIG)
        require(hash_stream(stack.enter_context(before.open('rb')), SCOPE['size'], check)['sha256'] == SCOPE['sha256'],
                'The Fureraba native movie differs from its confirmed stock hash')
        media = {key: upload[key] for key in ('sha256', 'size')}
        checked_copy(upload['source'], after, media, SCOPE['size'], check, code='upload_changed')
        validate(before, after, room, check, picture_scope(profile))
        out = room / 'authored.arc'
        with after.open('rb') as film, out.open('xb') as output:
            codec.rebuild(stock_handle, index, {member.key: film}, output, CONFIG)
        with out.open('rb') as output, (room / 'member.mpg').open('xb') as reread:
            fresh = codec.inspect(output, CONFIG)
            replaced, = fresh.members
            require(replaced.name == member.name and replaced.size == member.size and replaced.state.offset == STOCK['size'],
                    'Fureraba ARC20 did not rebind the exact movie')
            codec.read_member(output, fresh, replaced.key, reread, CONFIG)
            output.seek(0)
            result = hash_stream(output, RESULT_SIZE, check)
        with (room / 'member.mpg').open('rb') as reread:
            require(hash_stream(reread, SCOPE['size'], check) == media, 'Fureraba ARC20 native reread differs from the accepted movie')
        require(result['size'] == RESULT_SIZE, 'Fureraba ARC20 exceeded its native layout')
        yield [dict(row, **result, path=out, **{FIELD: True}) if row is final[0] else row for row in outputs], []


def write(profile, item, original, target, output, checkpoint):
    if not matches(profile) or item['path'] != item['name'] or item['name'] != ARC:
        raise PatchError('invalid_outputs')
    if item['original'] != STOCK or item['output']['size'] != RESULT_SIZE:
        raise PatchError('source_changed')
    check = checkpoint or (lambda: None)
    physical = arc20_stock_delta.verified_ranges(original, target, STOCK['size'], RESULT_SIZE,
        lambda ordinal, raw: ordinal == 0 and raw.split(b'\0', 1)[0] == MEMBER.encode('ascii'),
        lambda _original, _target, _ordinal, old_offset, old_size, new_offset, new_size:
            0 if (old_offset, old_size, new_offset, new_size) ==
                 (OFFSET, SCOPE['size'], STOCK['size'], SCOPE['size']) else -1, check)
    cursor = 0
    extents = list(physical)
    scope = picture_scope(profile)
    for position, width in (*scope['ranges'], (scope['size'], 0)):
        if cursor < position:
            extents.append((OFFSET+cursor, STOCK['size']+cursor, position-cursor))
        cursor = position+width
    proof = delta_shifted_xor.encode(original, target, output, STOCK['size'], RESULT_SIZE, extents, check)
    if (proof['original_sha256'] != STOCK['sha256'] or proof['output_sha256'] != item['output']['sha256']
            or proof['literal_bytes']):
        raise PatchError('output_changed')
    return proof


@contextmanager
def after(previous, runtime, profile, plan, originals, scratch, check):
    with previous as (outputs, extras):
        with ready(runtime, profile, plan, outputs, originals, extras, scratch, check) as merged:
            yield merged
