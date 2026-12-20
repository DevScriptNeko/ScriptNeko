# SPDX-License-Identifier: GPL-3.0-only
"""Admit prepared WebM changes on two pinned LUNARiA opening carriers."""

from pathlib import Path
from tempfile import TemporaryDirectory

from plugins.vn_luca.lunaria_movie_bank import CREDIT_MOTION_PROFILE, SIX_OPENING_WINDOWS_PROFILE, UNIFIED_OPENINGS_PROFILE

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_lunaria_mvt_auxiliary import FRAME, capture, require
from .game_patch_tokyo_babel_mpeg import trusted_tools
from .lunaria_opening_webm import MAX_FILE, OPENINGS, verify_prepared_opening


PROFILE = ('profile_lunaria:windows-local-native-authored-en-verified-openings', '1.8.0')
CREDIT_PROFILE = ('profile_lunaria:windows-local-native-authored-en-verified-opening-credits', '1.9.0')
DEFAULT = ('profile_lunaria:windows-local-native-authored-en-mvt-v4', '1.4.0')
PREFIX = 'scriptneko-lunaria-opening'
SLOTS = {
    'files/movie/1stop.webm': (47_657_304, {1879: 1906}, 65_000_000),
    'files/movie/2ndop.webm': (57_819_648, {1890: 1920, 2361: 2400}, 112_000_000),
}
CREDIT_SLOTS = {**SLOTS, 'files/movie/2ndop.webm': (57_819_648, {3415: 3565}, 112_000_000)}
UNIFIED_SLOTS = {**SLOTS, 'files/movie/2ndop.webm': (57_819_648, {1890: 1920, 2361: 2400, 3415: 3565}, 160_000_000)}
SIX_OPENING_SLOTS = {
    'files/movie/1stop.webm': (47_657_304, {1879: 1906, 2072: 2196}, 73_000_000),
    'files/movie/2ndop.webm': (57_819_648, {1890: 1920, 2361: 2400, 2400: 2550, 3415: 3565}, 264_000_000),
}
UPLOADS = {f'{PREFIX}/{Path(name).name}': name for name in SLOTS}


def matching(profile):
    return bool(profile) and (profile.get('profile_id'), profile.get('version')) in (PROFILE, CREDIT_PROFILE, CREDIT_MOTION_PROFILE, UNIFIED_OPENINGS_PROFILE, SIX_OPENING_WINDOWS_PROFILE)


def slots_for(profile):
    identity = (profile.get('profile_id'), profile.get('version')) if profile else None
    if identity == SIX_OPENING_WINDOWS_PROFILE:
        return SIX_OPENING_SLOTS
    if identity == UNIFIED_OPENINGS_PROFILE:
        return UNIFIED_SLOTS
    return CREDIT_SLOTS if identity in (CREDIT_PROFILE, CREDIT_MOTION_PROFILE) else SLOTS


def selections(profile, plan, extras):
    enabled = matching(profile)
    proposals = [row for row in extras if row['path'].partition('/')[0].casefold() == PREFIX]
    reserved = any(row['path'].casefold() in SLOTS for row in extras)
    require(not (enabled and reserved), 'Use the prepared LUNARiA opening upload names', 'conflict')
    if not proposals:
        return {}
    require(enabled, 'Choose the optional LUNARiA prepared opening profile', 'lineage')
    captured = {row['name']: row for row in plan['files'] if row['name'] == row['path']}
    for path, (size, _, _) in SLOTS.items():
        row = captured.get(path, {})
        require((row.get('size'), row.get('sha256')) == (size, OPENINGS[path][0]),
                'Capture both exact LUNARiA openings from the installed game', 'lineage')
    slots = slots_for(profile)
    chosen = {}
    for row in proposals:
        name = UPLOADS.get(row['path'])
        require(name is not None and name not in chosen, 'Choose a distinct LUNARiA opening', 'conflict')
        require(0 < row['size'] <= slots[name][2], 'Prepared LUNARiA opening exceeds its size limit', 'limit')
        chosen[name] = row
    return chosen


def frame_facts(decoder, movie, trace, frame_count, checkpoint):
    rectangle = (0, 0, 1920, 1080)
    lines = capture(decoder, movie, trace, rectangle, checkpoint)
    require({b'#tb 0: 1/1000', b'#dimensions 0: 1920x1080'}.issubset(lines),
            'Prepared LUNARiA opening changes decoded video geometry or time base')
    matches = [FRAME.fullmatch(line) for line in lines if not line.startswith(b'#')]
    require(len(matches) == frame_count and all(row and int(row[4]) == 3_110_400 for row in matches),
            'Prepared LUNARiA opening does not decode all original video samples')
    return [row.groups() for row in matches]


def verify_decoded(decoder, before, after, room, name, groups, changed, checkpoint):
    frame_count = OPENINGS[name][1]
    stock = frame_facts(decoder, before, room / 'stock.sha256', frame_count, checkpoint)
    candidate = frame_facts(decoder, after, room / 'candidate.sha256', frame_count, checkpoint)
    affected = {frame for start in changed for frame in range(start, groups[start])}
    changed_frames = set()
    for index, (old, new) in enumerate(zip(stock, candidate, strict=True)):
        require(old[:4] == new[:4], 'Prepared LUNARiA opening changes decoded frame timing')
        if old[4] != new[4]:
            changed_frames.add(index)
    require(changed_frames and changed_frames <= affected,
            'Prepared LUNARiA opening changes frames outside its qualified groups or has no visible edit')


def admit(profile, plan, outputs, originals, extras, checkpoint):
    chosen = selections(profile, plan, extras)
    if not chosen:
        return extras
    aligned = {row['name']: row for row in outputs}
    replacements = {}
    slots = slots_for(profile)
    with trusted_tools(checkpoint) as (decoder, _):
        for name, row in chosen.items():
            size, groups, cap = slots[name]
            stock_sha = OPENINGS[name][0]
            native = aligned.get(name, {})
            require((native.get('size'), native.get('sha256')) == (size, stock_sha),
                    'Prepared LUNARiA opening conflicts with another native export', 'conflict')
            source, uploaded = originals[name], row['source']
            with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as original, \
                    open_readonly(uploaded.parent, uploaded.name, prevent_changes=True, writable_parents=True) as prepared:
                expected = {'size': row['size'], 'sha256': row['sha256']}
                require(hash_stream(prepared, cap, checkpoint) == expected,
                        'Prepared LUNARiA opening changed after upload', 'upload_changed')
                prepared.seek(0)
                try:
                    changed = verify_prepared_opening(original, prepared, name, tuple(groups), checkpoint, exact=False, prepared_max_file=max(MAX_FILE, cap))
                except GameAssetError:
                    raise
                except ValueError as exc:
                    raise GameAssetError('invalid', str(exc)) from exc
                with TemporaryDirectory(prefix='lunaria-opening-frames-', dir=uploaded.parent) as folder:
                    verify_decoded(decoder, source, uploaded, Path(folder), name, groups, changed, checkpoint)
            replacements[name] = {'path': uploaded, **expected}
    for name, replacement in replacements.items():
        aligned[name].update(replacement)
    consumed = {row['path'] for row in chosen.values()}
    return [row for row in extras if row['path'] not in consumed]
