# SPDX-License-Identifier: GPL-3.0-only
"""Admit a prepared Summer IGA to the existing baseline-bound patch builder."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_flowers_opening import decode_trace, trusted_decoder


FILE = 'video.iga'
SIZE = 151601186
SHA = '88142b42e8858f3c1282b5c4663b73fe6dac6b9367979ecabcc7e320b7b17b17'
CODEC = 'vn_innocent_grey:flowers-summer-opening'
PROFILE = ('profile_flowers_ete_localization:windows-steam-858940-iga-opening-en-v3', '1.2.0')
EXPANDED_PROFILE = ('profile_flowers_ete_localization:windows-steam-858940-iga-opening-en-v4', '1.3.0')
COMBINED_PROFILE = ('profile_flowers_ete_localization:windows-steam-858940-en-history-opening', '1.6.0')
EXPANDED_VARIANT = 'flowers-summer-en-seventeen-iga-opening-intervals-v3'
VARIANTS = {
    PROFILE: 'flowers-summer-en-eleven-iga-opening-intervals-v2',
    EXPANDED_PROFILE: EXPANDED_VARIANT,
    COMBINED_PROFILE: EXPANDED_VARIANT,
}
EXPANDED_DISPLAY_EDITABLE = ((0, 592), (592, 762), (762, 790), (790, 808), (808, 927), (927, 1039), (1039, 1200), (1200, 1600), (1600, 1713), (1713, 2043), (2043, 2126), (2154, 2181), (2181, 2209), (2209, 2234), (2234, 2625), (2625, 2845), (2845, 3240))
DISPLAY_EDITABLE = ((0, 592), (592, 762), (762, 790), (790, 808), (808, 927), (1039, 1200), (1200, 1600), (1713, 2043), (2234, 2625), (2625, 2845), (2845, 3240))


def match_summer_movie(plan, extras):
    if not any(row['name'] == row['path'] == FILE and (row['sha256'], row['size']) == (SHA, SIZE)
               for row in plan['files']):
        return None
    candidate = next((item for item in extras if item['path'].casefold() == FILE), None)
    if candidate is not None and (candidate['path'], candidate['size']) != (FILE, SIZE):
        raise GameAssetError('invalid', 'The prepared Summer movie must keep the exact video.iga path and length')
    return candidate


def compare_traces(original, prepared, *, editable=DISPLAY_EDITABLE):
    total = {b'0': 0, b'1': 0}
    changed = False
    if len(original) != len(prepared):
        raise GameAssetError('invalid', 'Prepared Summer opening changed the decoded trace length')
    for before, after in zip(original, prepared, strict=True):
        if before.startswith(b'#') and before == after:
            continue
        left, right = ([value.strip() for value in row.split(b',')] for row in (before, after))
        if len(left) != 6 or left[0] not in total or left[:-1] != right[:-1] or len(right) != 6:
            raise GameAssetError('invalid', 'Prepared Summer opening changed a decoded stream header or timestamp')
        frame = total[left[0]]
        total[left[0]] += 1
        if left[-1] == right[-1]:
            continue
        if left[0] == b'1' or not any(lo <= frame < hi for lo, hi in editable):
            raise GameAssetError('invalid', 'Prepared Summer opening changed audio or pixels outside its qualified ranges')
        changed = True
    if total != {b'0': 3240, b'1': 4500} or not changed:
        raise GameAssetError('invalid', 'Prepared Summer opening did not preserve native stream counts or contains no edits')


@contextmanager
def prepare_summer_release(runtime, profile, plan, outputs, originals, extras, release_root, check):
    candidate = match_summer_movie(plan, extras)
    if candidate is None:
        yield outputs, extras
        return
    native_source = [row for row in profile['sources'] if row['name'] == FILE]
    identity = profile['profile_id'], profile['version']
    variant = VARIANTS.get(identity)
    if variant is None or len(native_source) != 1:
        raise GameAssetError('lineage', 'Prepared Summer opening requires its exact profile')
    archive = native_source[0]['archive']
    config = {'variant': variant}
    if archive['codec_id'] != CODEC or archive['config'] != config:
        raise GameAssetError('lineage', 'Prepared Summer opening requires its frozen exact profile')
    native = next((row for row in outputs if row['name'] == FILE), None)
    if native is None or (native['sha256'], native['size']) != (SHA, SIZE):
        raise GameAssetError('conflict', 'The prepared Summer opening would overwrite a changed native export')
    stock, uploaded = Path(originals[FILE]), Path(candidate['source'])
    expected = {'size': SIZE, 'sha256': candidate['sha256']}
    with trusted_decoder(check) as decoder, TemporaryDirectory(dir=release_root, prefix='flowers-summer-opening-') as temp:
        room = Path(temp)
        carrier = room / FILE
        with (open_readonly(stock.parent, stock.name, prevent_changes=True, writable_parents=True) as original,
              open_readonly(uploaded.parent, uploaded.name, prevent_changes=True, writable_parents=True) as proposed,
              carrier.open('xb') as snapshot):
            if hash_stream(proposed, SIZE, checkpoint=check) != expected:
                raise GameAssetError('upload_changed', 'The prepared Summer archive changed after upload')
            proposed.seek(0)
            while block := proposed.read(1024**2):
                check()
                snapshot.write(block)
            proposed.seek(0)
            before, after = room/'stock.mpg', room/'prepared.mpg'
            with runtime.plugins.operation('vn_innocent_grey', invocation=_scope()) as scope:
                scope.archive_codecs[CODEC].verify_prepared(original, proposed, before, after, check, config=config)
        compare_traces(decode_trace(decoder, before, room/'stock.hash', check),
                       decode_trace(decoder, after, room/'prepared.hash', check),
                       editable=EXPANDED_DISPLAY_EDITABLE if variant == EXPANDED_VARIANT else DISPLAY_EDITABLE)
        with carrier.open('rb') as verified:
            if hash_stream(verified, SIZE, checkpoint=check) != expected:
                raise GameAssetError('upload_changed', 'The release-owned Summer movie changed')
        yield [{**row, 'path': carrier, **expected} if row is native else row for row in outputs], [
            row for row in extras if row is not candidate
        ]
