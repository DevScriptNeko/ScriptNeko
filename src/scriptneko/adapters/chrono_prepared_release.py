# SPDX-License-Identifier: GPL-3.0-only
"""Merge guarded prepared Chrono carriers with the ordinary XP3 project export."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_root_letter_wmv import trusted_tool
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .chrono_media_contract import CAPTURE, SLOTS, require, selections
from . import chrono_combined_cx
from .chrono_native_fragments import coalesced, stock_ranges
from .chrono_strict_media import TOOLS, validate


CONFIG = {'variant': 'standard-unprotected-v1'}
ARCHIVE_LIMIT = CAPTURE[1] + 256 * 1024**2
EXTENT_FIELD = 'chrono_stock_exact_extents'


def raw_offset(record):
    require(len(record.segments) == 1, 'Chrono movie is not one native XP3 extent', 'invalid_outputs')
    segment = record.segments[0]
    require(segment.method == 0 and segment.original == segment.stored,
            'Chrono movie requires one uncompressed XP3 extent', 'invalid_outputs')
    return segment.offset


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras, lambda: (profile['profile_id'], profile['version']))
    if not chosen:
        yield outputs, extras
        return
    film_archive, original_size, pin = CAPTURE
    exact = {'size': original_size, 'sha256': pin}
    members = [row for row in outputs if row['name'] == film_archive]
    require(len(members) == 1 and original_size <= members[0]['size'] <= ARCHIVE_LIMIT,
            'Expected one native Chrono Data.xp3 export', 'invalid_outputs')
    ordinary = members[0]
    submitted_size = sum(row['size'] for row in chosen.values())
    require(disk_usage(scratch).free > ordinary['size'] + 2 * submitted_size + 256 * 1024**2,
            'Chrono XP3 archive staging needs more free space', 'limit')

    with TemporaryDirectory(prefix='sn-chrono-prepared-merge-', dir=scratch) as folder, ExitStack() as stack:
        root = Path(folder)
        tools = tuple(stack.enter_context(trusted_tool(spec, check)) for spec in TOOLS)
        original_path, current = originals[film_archive], ordinary['path']
        stock = stack.enter_context(open_readonly(original_path.parent, original_path.name, prevent_changes=True, writable_parents=True))
        regular = stack.enter_context(open_readonly(current.parent, current.name, prevent_changes=True, writable_parents=True))
        require(hash_stream(stock, original_size, checkpoint=check) == exact, 'Pinned Chrono carrier changed', 'source_changed')
        require(hash_stream(regular, ARCHIVE_LIMIT, checkpoint=check) == {key: ordinary[key] for key in ('size', 'sha256')},
                'Chrono editor export changed before merging media', 'output_changed')
        plugin = stack.enter_context(runtime.plugins.operation('vn_kirikiri', invocation=_scope()))
        codec = plugin.archive_codecs['vn_kirikiri:xp3']
        old_list, current_list = codec.inspect(stock, CONFIG), codec.inspect(regular, CONFIG)
        source = {entry.name: entry for entry in old_list.members}
        exported = {entry.name: entry for entry in current_list.members}
        require(set(source) == set(exported), 'Chrono editor export changed its native member names', 'output_changed')
        replacement = {}
        original_media, prepared_media = {}, {}
        for ordinal, (name, upload) in enumerate(chosen.items()):
            source_entry, destination_entry = source[name], exported[name]
            require(source_entry.state.raw == destination_entry.state.raw,
                    'Chrono movie preparation cannot overwrite an editor export of the same member', 'conflict')
            check()
            validation = root / str(ordinal)
            validation.mkdir()
            before, after = validation / 'stock.wmv', validation / 'prepared.wmv'
            with before.open('xb') as local:
                codec.read_member(stock, old_list, source_entry.key, local, CONFIG)
            expected_upload = {key: upload[key] for key in ('size', 'sha256')}
            _, expected_stock, stock_size, scope, dimensions = SLOTS[upload['path']]
            with before.open('rb') as pinned:
                require(hash_stream(pinned, stock_size, checkpoint=check) == {'size': stock_size, 'sha256': expected_stock},
                        'The native Chrono movie differs from capture', 'source_changed')
            checked_copy(upload['source'], after, expected_upload, stock_size + 8 * 1024**2, check, code='upload_changed')
            validate(before, after, validation, tools, scope, check, dimensions=dimensions)
            original_media[name], prepared_media[name] = before, (after, scope, expected_upload)
            replacement[destination_entry.key] = stack.enter_context(after.open('rb'))
        target = root / film_archive
        with target.open('xb') as output:
            codec.rebuild(regular, current_list, replacement, output, CONFIG)
        with target.open('rb') as fresh:
            revised = codec.inspect(fresh, CONFIG)
            indexed = {record.name: record for record in revised.members}
            require(set(indexed) == set(exported) and all(indexed[name].state.raw == entry.state.raw
                    for name, entry in exported.items() if name not in chosen),
                    'Chrono film merge changed an unrelated XP3 entry', 'output_changed')
            extents = [(0, 0, 11), (19, 19, original_size - 19)]
            for name, (prepared, scope, expected_upload) in prepared_media.items():
                native = indexed[name]
                reloaded = prepared.with_name('reloaded.wmv')
                with reloaded.open('xb') as extracted:
                    codec.read_member(fresh, revised, native.key, extracted, CONFIG)
                with reloaded.open('rb') as extracted:
                    require(hash_stream(extracted, expected_upload['size'], checkpoint=check) == expected_upload,
                            'Chrono XP3 did not reopen the prepared movie', 'output_changed')
                reloaded.unlink()
                extents.extend(stock_ranges(original_media[name], prepared, raw_offset(source[name].state),
                                            raw_offset(native.state), scope, check))
            fresh.seek(0)
            metadata = hash_stream(fresh, ARCHIVE_LIMIT, checkpoint=check)
        extents = coalesced(extents)
        exposed = metadata['size'] - sum(length for _source, _target, length in extents)
        identity = profile['profile_id'], profile['version']
        limit = 48 if identity in chrono_combined_cx.SIX_FILM_PROFILES else 24
        require(len(extents) < 60_000 and 0 < exposed <= limit * 1024**2,
                'Chrono patch exceeds its qualified stock transport budget', 'limit')
        field = chrono_combined_cx.FIELD if identity in chrono_combined_cx.PROFILES else EXTENT_FIELD
        item = dict(ordinary, path=target, **metadata, **{field: extents})
        consumed = {row['path'] for row in chosen.values()}
        yield [item if row is ordinary else row for row in outputs], [row for row in extras if row['path'] not in consumed]


@contextmanager
def prepare_after(previous, runtime, profile, plan, outputs, originals, extras, scratch, check):
    with previous(runtime, profile, plan, outputs, originals, extras, scratch, check) as (prior, remaining):
        with prepare(runtime, profile, plan, prior, originals, remaining, scratch, check) as result:
            yield result
