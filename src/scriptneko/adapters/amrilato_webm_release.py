# SPDX-License-Identifier: GPL-3.0-only
"""Install prepared openings into the already exported Amrilato WebP archive."""

from contextlib import ExitStack, contextmanager
from os import environ
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_sound_drop_core import member_pin, require, verify_stream
from scriptneko.adapters.game_patch_starnova_guard import TOOLS
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .amrilato_webm_guard import ARCHIVE_PIN, CARRIER, CLIP_LIMIT, CLIPS, UPLOADS, select, verify_movie


CONFIG = {'variant': 'rpa-3.0-single-segment-data-v1'}
MAX_ARCHIVE = ARCHIVE_PIN[0] + 3 * CLIP_LIMIT
DECODER_ENV = 'SCRIPTNEKO_AMRILATO_TRUSTED_FFMPEG'


@contextmanager
def trusted_tools(check):
    candidate = Path(environ.get(DECODER_ENV, ''))
    require(candidate.is_absolute() and candidate.name.casefold() == 'ffmpeg.exe',
            'Configure the approved Amrilato WebM decoder', 'decoder_unavailable')
    with ExitStack() as stack:
        for name, pin in TOOLS.items():
            try:
                tool = stack.enter_context(open_readonly(candidate.parent, name, prevent_changes=True))
            except (OSError, ValueError) as error:
                raise GameAssetError('decoder_unavailable', 'Cannot open the approved Amrilato video tools') from error
            require(hash_stream(tool, 128 * 1024**2, check)['sha256'] == pin,
                    'The configured Amrilato video tools differ from the approved versions', 'decoder_unavailable')
        yield candidate, candidate.with_name('ffprobe.exe')


def merge(codec, room, stock, native, selected, check, decoders):
    with ExitStack() as stack:
        paths = [Path(stock), Path(native['path'])]
        original, exported = [stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True,
                                                               writable_parents=True)) for path in paths]
        verify_stream(original, ARCHIVE_PIN[0], {'size': ARCHIVE_PIN[0], 'sha256': ARCHIVE_PIN[1]}, check,
                      'Amrilato stock archive changed')
        export_meta = {key: native[key] for key in ('size', 'sha256')}
        verify_stream(exported, MAX_ARCHIVE, export_meta, check, 'Amrilato archive export changed')
        indices = [codec.inspect(stream, CONFIG) for stream in (original, exported)]
        before, edited = ({row.name: row for row in index.members} for index in indices)
        require(tuple(before) == tuple(edited) and all(edited[name].key == row.key for name, row in before.items()),
                'Amrilato archive member identities changed', 'conflict')
        unchanged = {row.key: member_pin(codec, exported, row, check) for row in edited.values()}
        replacements = {}
        for number, (name, item) in enumerate(selected.items()):
            require(name in before, 'Amrilato stock opening is missing', 'lineage')
            fresh = edited[name]
            require(member_pin(codec, original, before[name], check) == unchanged[fresh.key] == CLIPS[name][:2],
                    'Amrilato stock opening changed', 'source_changed')
            source_path = room / f'source-{number}.webm'
            edited_path = room / f'candidate-{number}.webm'
            with source_path.open('xb') as file:
                codec.read_member(original, indices[0], before[name].key, file, CONFIG)
            metadata = {key: item[key] for key in ('size', 'sha256')}
            checked_copy(item['source'], edited_path, metadata, CLIP_LIMIT, check, code='upload_changed')
            verify_movie(source_path, edited_path, name, room, check, decoders)
            unchanged[fresh.key] = metadata['size'], metadata['sha256']
            replacements[fresh.key] = stack.enter_context(edited_path.open('rb'))
        output = room / 'archive.rpa'
        with output.open('xb') as handle:
            codec.rebuild(exported, indices[1], replacements, handle, CONFIG)
        with output.open('rb') as handle:
            final = codec.inspect(handle, CONFIG)
            require([(item.key, item.name) for item in final.members] ==
                    [(item.key, item.name) for item in indices[1].members],
                    'Amrilato movie merge changed archive member identities')
            for row in final.members:
                require(member_pin(codec, handle, row, check) == unchanged[row.key],
                        'Amrilato movie merge changed an unexpected native member')
            handle.seek(0)
            return dict(native, path=output, **hash_stream(handle, MAX_ARCHIVE, check))


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selected = select(profile, plan, extras)
    if not selected:
        yield outputs, extras
        return
    rows = [row for row in outputs if row['name'] == CARRIER]
    require(len(rows) == 1 and CARRIER in originals,
            'Export the original Amrilato title archive before merging the opening', 'lineage')
    native, = rows
    required = native['size'] + 2 * sum(row['size'] for row in selected.values()) + CLIP_LIMIT
    require(disk_usage(scratch).free >= required, 'Insufficient temporary disk space for the Amrilato opening', 'limit')
    with (TemporaryDirectory(dir=scratch, prefix='sn-amrilato-prepared-') as directory,
          trusted_tools(check) as decoders, runtime.plugins.operation('vn_renpy_container', invocation=_scope()) as provider):
        codec = provider.archive_codecs['vn_renpy_container:rpa3']
        result = merge(codec, Path(directory), originals[CARRIER], native, selected, check, decoders)
        yield [result if row['name'] == CARRIER else row for row in outputs], [
            row for row in extras if row['path'] not in UPLOADS]


@contextmanager
def after_everlasting(previous, runtime, profile, plan, outputs, originals, extras, scratch, check):
    with previous(profile, plan, outputs, originals, extras, scratch, check) as (native, remaining):
        with prepare(runtime, profile, plan, native, originals, remaining, scratch, check) as result:
            yield result
