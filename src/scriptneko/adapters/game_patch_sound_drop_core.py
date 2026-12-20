# SPDX-License-Identifier: GPL-3.0-only
"""Isolated Sound of Drop movie admission; rebuilds the *exported* RPA.

This is not registered with the host. Movie verification is deliberately a
separate mandatory argument until the native Matroska verifier is qualified.
"""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy


PROFILE = ('profile_sound_drop_native_templates:steam-windows-en-exact-continuation-predecessors', '1.5.0')
ARCHIVE = 'game/archive.rpa'
SOURCE_PIN = (1_208_644_099, 'cfcad954dbd0280810281c14815e6c8b315ba7aca6295f7f401da56fac1382a3')
CONFIG = {'variant': 'rpa-3.0-python2-single-segment-v1'}
FOLDER = 'scriptneko-sound-drop'
MEMBERS = {
    'videos/ED_another.mkv': (80_864_382, 'e253f23bb1161c0096e4ef43cbee23095abc01cd0c231c5be0ec73131aa8a60d'),
    'videos/ED_good.mkv': (82_202_199, '48ae96310e3b86f8fb0ff2ad77b585389516ed1757fba799ace9c23dec3f6e49'),
    'videos/ED_true.mkv': (70_712_536, '5187d31abe0aeecad11e424866803a8018e3ba1a58258c2f76900aa00c7a87b1'),
    'videos/OP.mkv': (99_471_021, '8a3593b2b55452d370a22142d6030eef2b58a0580f0d6dec75b899bd531df41d'),
    'tl/chinese/videos/OP.mkv': (244_458_930, '7553280b55618b36034cefb689c56b304a12a1db091f5555a8a4a6726faba4d1'),
}
UPLOADS = {FOLDER + '/' + member: member for member in MEMBERS}
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = SOURCE_PIN[0] + (len(MEMBERS) + 1) * MAX_MEMBER


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


def selections(profile, plan, extras):
    chosen = [row for row in extras if row['path'].split('/')[0].casefold() == FOLDER]
    if not chosen:
        return {}
    require((profile['profile_id'], profile['version']) in (PROFILE, ('profile_sound_drop_native_templates:steam-windows-en-native-save-slot-caption', '1.6.0'), ('profile_sound_drop_native_templates:steam-windows-en-native-window-title', '1.7.0'), ('profile_sound_drop_native_templates:steam-windows-en-native-shell-icons', '1.8.0'), ('profile_sound_drop_native_templates:steam-windows-en-native-choice-prompt-speakers', '1.9.0')),
            'Select the exact Sound of Drop source-continuation recipe', 'lineage')
    require(len({row['path'] for row in chosen}) == len(chosen) and all(row['path'] in UPLOADS for row in chosen),
            'Use unique, exact Sound of Drop prepared movie paths', 'conflict')
    source_rows = [row for row in plan['files'] if row['name'] == row['path'] == ARCHIVE]
    require(len(source_rows) == 1 and (source_rows[0]['size'], source_rows[0]['sha256']) == SOURCE_PIN,
            'Prepared Sound of Drop media requires the exact captured edition', 'lineage')
    require(all(0 < row['size'] <= MAX_MEMBER for row in chosen), 'A prepared movie exceeds the native bound', 'limit')
    return {UPLOADS[row['path']]: row for row in chosen}


def member_pin(codec, stream, member, check):
    check()
    return member.size, codec.copy(stream, member.state.offset, member.size).hex()


def verify_stream(stream, maximum, expected, check, message):
    try:
        observed = hash_stream(stream, maximum, check)
    except PatchError as error:
        if error.code in {'cancelled', 'shutdown'}:
            raise
        raise GameAssetError('source_changed', message) from error
    require(observed == expected, message, 'source_changed')


def capture(codec, stream, index, member, path):
    with path.open('xb') as sink:
        codec.read_member(stream, index, member.key, sink, CONFIG)


def merge_verified(codec, exported, index, replacements, carrier, check):
    """Keep every native exported member except the explicitly replaced movies."""
    by_key = {row.key: row for row in index.members}
    require(len(by_key) == len(index.members) and set(replacements) <= set(by_key),
            'Archive member identities are ambiguous', 'conflict')
    expected = {row.key: member_pin(codec, exported, row, check) for row in index.members}
    with ExitStack() as stack:
        streams = {}
        for key, path in replacements.items():
            stream = stack.enter_context(path.open('rb'))
            metadata = hash_stream(stream, MAX_MEMBER, check)
            expected[key] = metadata['size'], metadata['sha256']
            stream.seek(0)
            streams[key] = stream
        with carrier.open('xb') as target:
            codec.rebuild(exported, index, streams, target, CONFIG)
    with carrier.open('rb') as target:
        fresh = codec.inspect(target, CONFIG)
        require([(row.key, row.name) for row in fresh.members] == [(row.key, row.name) for row in index.members],
                'Native member identities changed during media merge')
        for row in fresh.members:
            require(member_pin(codec, target, row, check) == expected[row.key],
                    'A native exported member changed during media merge')
        target.seek(0)
        return hash_stream(target, MAX_ARCHIVE, check)


@contextmanager
def prepare_sound_drop_release(profile, plan, outputs, originals, extras, scratch, check, *, codec, verify_movie):
    """Mandatory verifier must reject bad codecs, clocks, sound and metadata.

    The caller must lease a qualified local decoder for the full context. There
    is deliberately no permissive default verifier or public host registration.
    """
    chosen = selections(profile, plan, extras)
    if not chosen:
        yield outputs, extras
        return
    native = [row for row in outputs if row['name'] == ARCHIVE]
    require(len(native) == 1, 'Prepared media requires one native RPA export', 'conflict')
    exported_row, = native
    require(0 < exported_row['size'] <= MAX_ARCHIVE, 'Native export exceeds the bounded RPA size', 'limit')
    required = exported_row['size'] + 2 * sum(row['size'] for row in chosen.values()) + max(
        facts[0] for facts in MEMBERS.values()) + 128 * 1024**2
    require(disk_usage(scratch).free >= required, 'Insufficient space for prepared Sound of Drop media', 'limit')
    with TemporaryDirectory(dir=scratch, prefix='sn-sound-drop-media-') as directory, ExitStack() as stack:
        room = Path(directory)
        original_path, exported_path = Path(originals[ARCHIVE]), Path(exported_row['path'])
        original = stack.enter_context(open_readonly(original_path.parent, original_path.name,
                prevent_changes=True, writable_parents=True))
        exported = stack.enter_context(open_readonly(exported_path.parent, exported_path.name,
                prevent_changes=True, writable_parents=True))
        verify_stream(original, SOURCE_PIN[0], {'size': SOURCE_PIN[0], 'sha256': SOURCE_PIN[1]}, check,
                      'Captured source archive changed')
        verify_stream(exported, MAX_ARCHIVE, {key: exported_row[key] for key in ('size', 'sha256')}, check,
                      'Native export changed before the media merge')
        original.seek(0)
        exported.seek(0)
        source_index, export_index = codec.inspect(original, CONFIG), codec.inspect(exported, CONFIG)
        require([(r.key, r.name) for r in source_index.members] == [(r.key, r.name) for r in export_index.members],
                'Exported archive changed its native member identities', 'conflict')
        original_members = {r.name: r for r in source_index.members}
        export_members = {r.name: r for r in export_index.members}
        require(set(MEMBERS) <= set(original_members), 'Native movie members are missing', 'lineage')
        for member, pin in MEMBERS.items():
            require(member_pin(codec, original, original_members[member], check) == pin,
                    'Captured native movie changed', 'source_changed')
            require(member_pin(codec, exported, export_members[member], check) == pin,
                    'Native export already changed a prepared movie', 'conflict')
        replacements = {}
        for number, (member, extra) in enumerate(chosen.items()):
            stock, prepared = room/f'original-{number}.mkv', room/f'prepared-{number}.mkv'
            capture(codec, original, source_index, original_members[member], stock)
            checked_copy(extra['source'], prepared, {key: extra[key] for key in ('size', 'sha256')},
                         MAX_MEMBER, check, code='upload_changed')
            require(extra['sha256'] != MEMBERS[member][1],
                    'Prepared movie has no change')
            verify_movie(stock, prepared, member, room, check)
            replacements[export_members[member].key] = prepared
            stock.unlink()
        carrier = room/'archive.rpa'
        metadata = merge_verified(codec, exported, export_index, replacements, carrier, check)
        updated = [dict(row, path=carrier, **metadata) if row['name'] == ARCHIVE else row for row in outputs]
        remaining = [row for row in extras if row['path'] not in UPLOADS]
        yield updated, remaining
