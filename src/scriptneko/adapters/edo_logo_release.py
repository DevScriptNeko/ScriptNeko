# SPDX-License-Identifier: GPL-3.0-only
"""Admission and preparation of one donor-based Edo Blossoms logo interval."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import delta_shifted_xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .prepared_kb2j import compare_frames, decoder_lease, frame_manifest, require
from .prepared_kb2j_core import InvalidWindow, MIB, Scope, rebuild


DEFAULT = ('profile_hakuoki_edo_blossoms:windows-733340-en-audio-qualified-and-disjoint-gallery', '2.7.0')
OPTION = ('profile_hakuoki_edo_blossoms:windows-733340-en-and-prepared-720p-logo', '2.8.0')
FOLDER = 'scriptneko-prepared-edo-logo'
UPLOAD = f'{FOLDER}/interval.bk2'
CPK = 'data/MOVIE.cpk'
PAC = 'data/MOVIE00002.pac'
CODEC = 'vn_dwpack:edo-logo-pac'
COMPANIONS = {
    CPK: (100_007, 'ac21754227bcaf79d7ebc4b641b5ad8da0bfcaaf12ca520f9775cea0981ec81e'),
    PAC: (1_114_516_529, 'da241edc0914b535679fa8d710b2ba3e9ab22c0ae542211f4015fea86dc9f6e7'),
}
SCOPE = Scope(
    'bee90d0d49d87b85f6af243a7bef98b2a6e7c2e2e48c973d881f0d25717bdfff', 5_303_068,
    224, 0, 8, (10_000_000, 333_667), 16,
    '80c67bb9c3ac6cdf6fa16b1a19d29ae85dc7c2e4e995cab9bc6df0be88a2648b', 155,
    'bfed166f26863eba581d54caf24a6c7c9f33da8a78c552ff9ac9d3ec354dba54', 'logo_vita_if_low.usm',
)
DONOR_LIMIT = 2 * MIB
SPANS = 'edo_logo_stock_ranges'


def applies(profile):
    return (profile.get('profile_id'), profile.get('version')) == OPTION


def same_root_addition(root, original_pins, optional_pins):
    prefix = root.casefold() + '/' if root else ''
    added = {(prefix + name.casefold(), digest) for name, (_, digest) in COMPANIONS.items()}
    return original_pins.isdisjoint(added) and optional_pins == original_pins | added


def pin(row):
    return row.get('size'), row.get('sha256')


def stock_rows(plan):
    rows = {row['name']: row for row in plan['files']}
    require(len(rows) == len(plan['files']), 'Edo Blossoms capture repeats a file', 'lineage')
    for name, expected in COMPANIONS.items():
        row = rows.get(name, {})
        require(row.get('path') == name and pin(row) == expected,
                'Capture the exact Edo Blossoms movie PAC and CPK', 'lineage')
    return rows


def select_upload(plan, files, profile_lookup):
    related = [row for row in files if row['path'].split('/', 1)[0].casefold() == FOLDER]
    if not related:
        return None
    require(applies(profile_lookup()), 'Choose the optional Edo Blossoms 720p logo profile', 'lineage')
    require(len(related) == len(files) == 1 and related[0]['path'] == UPLOAD,
            'Supply only the prepared Edo Blossoms logo interval')
    require(type(related[0]['size']) is int and 52 < related[0]['size'] <= DONOR_LIMIT,
            'Prepared Edo Blossoms logo exceeds its size limit', 'limit')
    stock_rows(plan)
    return related[0]


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    if not applies(profile):
        yield outputs, extras
        return
    upload = select_upload(plan, extras, lambda: profile)
    require(upload is not None, 'Supply the prepared Edo Blossoms 720p logo interval')
    captured = stock_rows(plan)
    exported = {row['name']: row for row in outputs}
    require(len(exported) == len(outputs) and exported.keys() == captured.keys(),
            'The Edo Blossoms export does not match the capture', 'lineage')
    require(all(pin(row) == pin(captured[name]) for name, row in exported.items()),
            'Use native export for text and graphic edits with this prepared logo option', 'conflict')
    with (TemporaryDirectory(dir=scratch, prefix='sn-edo-logo-') as name,
          decoder_lease(check) as decoder,
          runtime.plugins.operation('vn_dwpack', invocation=_scope()) as context):
        room = Path(name)
        codec = context.archive_codecs[CODEC]
        stock, donor, revised, delivery = (room / path for path in ('stock.bk2', 'donor.bk2', 'revised.bk2', 'logo.pac'))
        checked_copy(upload['source'], donor, {key: upload[key] for key in ('size', 'sha256')}, DONOR_LIMIT,
                     check, code='upload_changed')
        cpk = Path(originals[CPK])
        pac = Path(originals[PAC])
        with (open_readonly(cpk.parent, cpk.name, prevent_changes=True, writable_parents=True) as index,
              open_readonly(pac.parent, pac.name, prevent_changes=True, writable_parents=True) as archive):
            for path, source in ((CPK, index), (PAC, archive)):
                size, digest = COMPANIONS[path]
                require(pin(hash_stream(source, size, check)) == (size, digest),
                        'The leased Edo Blossoms movie baseline changed', 'source_changed')
            stock.write_bytes(codec.exact_logo(archive))
            try:
                with stock.open('rb') as old, donor.open('rb') as clip, revised.open('xb') as out:
                    rebuild(old, clip, out, SCOPE, check=check)
            except InvalidWindow as error:
                raise GameAssetError('invalid', str(error)) from error
            compare_frames(
                frame_manifest(decoder, stock, room / 'stock.txt', SCOPE.count, check),
                frame_manifest(decoder, donor, room / 'donor.txt', SCOPE.end, check),
                frame_manifest(decoder, revised, room / 'revised.txt', SCOPE.count, check),
                SCOPE.first, SCOPE.end,
            )
            require(0 < revised.stat().st_size < 8*MIB, 'Edo Blossoms logo exceeds the native member limit', 'limit')
            with delivery.open('xb') as out:
                spans = codec.write_prepared(archive, out, revised.read_bytes(), check)
        with delivery.open('rb') as out:
            changed = hash_stream(out, COMPANIONS[PAC][0] + 8*MIB, check)
        result = exported[PAC] | changed | {'path': delivery, SPANS: spans}
        yield [result if row['name'] == PAC else row for row in outputs], []


def validate_package(profile, files, by_name, extras):
    if not applies(profile):
        return
    rows = {row['name']: row for row in files}
    if (extras or any(name not in rows or rows[name]['path'] != name or pin(rows[name]['original']) != expected
                      for name, expected in COMPANIONS.items())
            or {row['name'] for row in files if row['payload'] is not None} != {PAC}
            or not by_name.get(PAC, {}).get(SPANS)):
        raise PatchError('invalid_outputs')


@contextmanager
def after(previous, runtime, profile, plan, originals, scratch, check):
    with previous as (outputs, extras):
        with prepare(runtime, profile, plan, outputs, originals, extras, scratch, check) as ready:
            yield ready


def encode(item, original, target, destination, copies, check):
    if item['name'] != PAC or item['path'] != PAC or pin(item['original']) != COMPANIONS[PAC] or not copies:
        raise PatchError('invalid_outputs')
    result = delta_shifted_xor.encode(original, target, destination, item['original']['size'],
                                      item['output']['size'], copies, check)
    if result['literal_bytes'] != 0:
        raise PatchError('invalid_outputs')
    return result
