# SPDX-License-Identifier: GPL-3.0-only
"""Detached release hooks for the optional Amnesia prepared MPEG source contract."""

from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream

from . import amnesia_prepared_mpeg as contract


DECODER_ENV = 'SCRIPTNEKO_AMNESIA_TRUSTED_FFMPEG'
SPANS = 'amnesia_native_prepared_stock_ranges'
MIB = 1024**2


@contextmanager
def decoder_lease(check):
    path = Path(os.environ.get(DECODER_ENV, ''))
    contract.require(path.is_absolute() and path.name.casefold() == 'ffmpeg.exe',
                     'Select the approved local MPEG-1 verification tool', 'decoder_unavailable')
    with ExitStack() as stack:
        try:
            handle = stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True))
            contract.require(hash_stream(handle, 128*MIB, check)['sha256'] == contract.DECODER_SHA,
                             'The local verification tool does not match the approved build', 'decoder_unavailable')
        except (OSError, GameLibraryPathError) as error:
            raise GameAssetError('decoder_unavailable', 'The local MPEG-1 verification tool is unavailable') from error
        yield path


def frame_table(tool, path, out, check):
    args = ('-v', 'error', '-nostdin', '-xerror', '-protocol_whitelist', 'file', '-threads', '1',
            '-f', 'mpeg', '-copyts', '-i', path, '-map', '0:v:0', '-an', '-fps_mode', 'passthrough',
            '-enc_time_base:v', 'demux', '-threads:v', '1', '-c:v', 'rawvideo',
            '-f', 'framehash', '-hash', 'sha256', 'pipe:1')
    return trace(tool, args, out, check, maximum=MIB)


def slot_pin(slot):
    return {'size': slot.size, 'sha256': slot.sha}


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    if not contract.matches(profile):
        yield outputs, extras
        return
    selected = contract.selections(plan, extras, lambda: profile)
    contract.require(bool(selected), 'Add a prepared picture for either Amnesia clip')
    stock_outputs = {row['name']: row for row in outputs}
    contract.require(len(stock_outputs) == len(outputs) and stock_outputs.keys() == contract.SLOTS.keys(),
                     'The Amnesia export does not contain both exact original clips', 'lineage')
    for name, slot in contract.SLOTS.items():
        contract.require({key: stock_outputs[name][key] for key in ('size', 'sha256')} == slot_pin(slot),
                         'A prepared Amnesia picture conflicts with an existing native edit', 'conflict')
    with TemporaryDirectory(dir=scratch, prefix='sn-amnesia-prepared-') as folder, decoder_lease(check) as decoder:
        room = Path(folder)
        prepared = {}
        for name, upload in selected.items():
            slot = contract.SLOTS[name]
            stem = Path(name).stem
            donor, target = room/f'{stem}.m1v', room/f'{stem}.mpeg'
            checked_copy(upload['source'], donor, {key: upload[key] for key in ('size', 'sha256')},
                         contract.MAX_DONOR, check, code='upload_changed')
            original = Path(originals[name])
            with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as handle:
                original_bytes = handle.read(slot.size+1)
                output, copies = contract.assemble(original_bytes, donor.read_bytes(), slot)
                with target.open('xb') as file:
                    file.write(output)
                contract.compare_frame_tables(frame_table(decoder, original, room/f'{stem}-before.txt', check),
                                              frame_table(decoder, target, room/f'{stem}-after.txt', check), slot)
            with target.open('rb') as file:
                evidence = hash_stream(file, slot.size, check)
            prepared[name] = stock_outputs[name] | evidence | {'path': target, SPANS: copies}
        yield [prepared.get(row['name'], row) for row in outputs], []


def validate_package(profile, files, by_name, extras):
    if not contract.matches(profile):
        return
    rows = {row['name']: row for row in files}
    edited = [row for row in files if row['payload'] is not None]
    if (extras or rows.keys() != contract.SLOTS.keys() or len(files) != len(rows) or not edited
            or any(row['path'] != name or row['original'] != slot_pin(contract.SLOTS[name])
                   or row['output']['size'] != contract.SLOTS[name].size for name, row in rows.items())
            or any(not by_name.get(row['name'], {}).get(SPANS) for row in edited)):
        raise PatchError('invalid_outputs')


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with previous as (outputs, extras):
        with prepare(profile, plan, outputs, originals, extras, scratch, check) as ready:
            yield ready
