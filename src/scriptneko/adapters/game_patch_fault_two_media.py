# SPDX-License-Identifier: GPL-3.0-only
"""Join stock-bound prepared Fault Two clips to the native project export."""

from contextlib import contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.plugins import _scope
from .game_patch_fault_one_media import MAX_MEMBER, merge, prepare_fault_one_after, tools
from .game_patch_fault_two_catalog import MOVIES, SOURCE_PINS
from .game_patch_sound_drop_core import require


PROFILE = ('profile_fault_milestone_two_graphics:steam-windows-prepared-webm-v5', '1.7.0')
EN_PREPARED_PROFILE = ('profile_fault_milestone_two_graphics:steam-windows-en-localized-credits-prepared-webm-v7', '1.9.0')
PREFIX = 'scriptneko-fault-two'
DECODER_ENV = 'SCRIPTNEKO_FAULT_TWO_TRUSTED_FFMPEG'
UPLOADS = {f'{PREFIX}/{member[0].rsplit("/", 1)[-1]}/{member[1]}': member for member in MOVIES}


EN_LOSSLESS_PROFILE = ('profile_fault_milestone_two_graphics:steam-windows-en-lossless-jpeg-gallery-and-clerk-v8', '1.10.0')


def selections(plan, extras):
    rows = [row for row in extras if row['path'].split('/', 1)[0].casefold() == PREFIX]
    if not rows:
        return {}
    paths = {row['path'] for row in rows}
    require(len(rows) == len(paths) and paths <= UPLOADS.keys(), 'Choose distinct supported Fault Two WebM paths', 'conflict')
    require(all(0 < row['size'] <= MAX_MEMBER for row in rows), 'A prepared Fault Two WebM exceeds its size bound', 'limit')
    captured = {row['name']: (row['size'], row['sha256']) for row in plan['files']
                if row['name'] == row['path'] and row['name'] in SOURCE_PINS}
    require(captured == SOURCE_PINS, 'Capture all three exact Fault Two WebM archives', 'lineage')
    return {UPLOADS[row['path']]: row for row in rows}


@contextmanager
def prepare_fault_two_media(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selected = selections(plan, extras)
    if not selected:
        yield outputs, extras
        return
    require((canonical_profile_id(profile['profile_id']), profile['version']) in (PROFILE, EN_PREPARED_PROFILE, EN_LOSSLESS_PROFILE, ('profile_fault_milestone_two_graphics:steam-windows-en-native-window-caption-v9', '1.11.0')), 'Select the exact Fault Two video recipe', 'lineage')
    carriers = {archive for archive, _ in selected}
    native = [row for row in outputs if row['name'] in carriers]
    require(len(native) == len(carriers) and {row['name'] for row in native} <= originals.keys(),
            'Export every captured archive containing a prepared Fault Two movie', 'conflict')
    required = sum(row['size'] for row in native) + 2 * sum(row['size'] for row in selected.values()) + 256*1024**2
    require(disk_usage(scratch).free >= required, 'Insufficient temporary space for Fault Two videos', 'limit')
    with (TemporaryDirectory(dir=scratch, prefix='sn-fault-two-webm-release-') as folder,
          tools(check, decoder_env=DECODER_ENV, label='Fault Two') as decoders,
          runtime.plugins.operation('vn_renpy_container', invocation=_scope()) as provider):
        codec = provider.archive_codecs['vn_renpy_container:rpa3-py2']
        merged = {}
        for i, row in enumerate(native):
            room = Path(folder) / f'carrier-{i}'
            room.mkdir()
            archive = row['name']
            case = {member: facts for (path, member), facts in MOVIES.items() if path == archive}
            uploads = {member: upload for (path, member), upload in selected.items() if path == archive}
            merged[archive] = merge(room, archive, row, originals[archive], uploads, codec, decoders, check,
                                    catalogue=case, captures=SOURCE_PINS, label='Fault Two')
        yield [merged.get(row['name'], row) for row in outputs], [row for row in extras if row['path'] not in UPLOADS]


@contextmanager
def prepare_fault_two_after(runtime, previous, profile, plan, outputs, originals, extras, scratch, check):
    with prepare_fault_one_after(runtime, previous, profile, plan, outputs, originals, extras, scratch, check) as pending:
        native, remaining = pending
        with prepare_fault_two_media(runtime, profile, plan, native, originals, remaining, scratch, check) as result:
            yield result
