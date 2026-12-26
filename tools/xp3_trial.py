# SPDX-License-Identifier: GPL-3.0-only
"""Run the offline folder scanner with only KiriKiri codecs, without importing a project.

Report counts and proof digests, never paths, script content, member names or a
reusable game profile. All rebuilds are temporary. Runtime support is unknown.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri.plugin import setup
from scriptneko.formats import FormatRegistry, FormatError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict, profile_to_dict
from scriptneko.game_library.inventory import list_relative_files
from scriptneko.game_library.paths import assert_unchanged, file_identity, open_readonly, validated_local_root
from scriptneko.sdk import Invocation, PluginContext
from scriptneko.sdk._scope import invocation_scope
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.scan import scan, validate_plan


def _check(ok):
    if not ok:
        raise ValueError('Inconsistent trial or invalid local directory')


def _providers(ids):
    _check(tuple(ids) == ('vn_kirikiri',))
    assets, formats = GameAssetRegistry(), FormatRegistry()
    context = PluginContext('vn_kirikiri')
    setup(context)
    for group, register in ((context.archive_codecs, assets.register_archive_codec),
                            (context.image_codecs, assets.register_image_codec),
                            (context.package_codecs, assets.register_package_codec),
                            (context.formats, formats.register)):
        for codec in group.values():
            register(codec)
    _check(not assets.list_profiles())
    return assets, formats


def _inventory(game):
    files, states = {}, Counter()
    for name in list_relative_files(game):
        if not kirikiri.interested(name):
            continue
        with open_readonly(game, name) as stream:
            files[name] = dict(file_identity(stream))
            head = stream.read(19)
            if not head:
                code = 'empty'
            elif not any(head):
                code = 'zero_prefix'
            elif len(head) < 19:
                code = 'short'
            else:
                code = 'signature' if head.startswith(b'XP3\r\n \n\x1a\x8bg\x01') else 'other'
            states[code] += 1
    _check(files)
    return files, dict(states)


def _digests(value):
    rows = (value,) if type(value) is str else tuple(value[k] for k in sorted(value))
    _check(rows and all(type(n) is str and re.fullmatch('[a-f0-9]{64}', n) for n in rows))
    return rows


def _proof(data):
    keys = ('original_sha256', 'noop_sha256', 'edited_sha256')
    before, exact, changed = map(data.get, keys)
    _check(before == exact and before != changed)
    if type(before) is dict:
        _check(type(changed) is dict and changed.keys() == before.keys())
    else:
        _check(type(before) is type(changed) is str)
    counts = ('bytes', 'members', 'editable', 'trials', 'lines', 'images')
    _check(all(type(data[k]) is int and data[k] >= 0 for k in counts) and data['trials'] > 0)
    return {**{k: data[k] for k in counts}, **{k: _digests(data[k]) for k in keys}}


def run(game, workspace, source=None, target='en', *, kag_unicode=False, shared_picker=False,
        wee3_music_metadata=False):
    game = validated_local_root(game)
    workspace = validated_local_root(workspace)
    _check(not workspace.is_relative_to(game)
           and not any(game.samefile(p) for p in (workspace, *workspace.parents)))
    for language in (source, target):
        _check(language is None or (type(language) is str and re.fullmatch(
            r'[A-Za-z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}', language)))
    _check(target)
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        files, statuses = _inventory(game)
        result = scan(game, _providers, source_locale=source, target_locale=target, temp_dir=workspace,
                      kag_unicode=kag_unicode, kunado_shared_picker=shared_picker,
                      wee3_music_metadata=wee3_music_metadata)
        summary = result.public()
        eligible = result.profile is not None
        evidence = []
        if eligible:
            _check(result.engine == kirikiri.ENGINE and result.lines > 0 and result.evidence)
            restored = profile_from_dict(profile_to_dict(result.profile))
            _check(tuple(validate_plan(restored)) == ('vn_kirikiri',))
            evidence = [_proof(row) for row in result.evidence]
            _check(len(evidence) == len(restored.sources))
            for k in ('lines', 'images'):
                _check(sum(row[k] for row in evidence) == summary[k])
        for path, identity in files.items():
            assert_unchanged(game, path, identity)
        _check(_inventory(game) == (files, statuses))
    return dict(archive_headers=statuses, archives=len(files), plan=eligible,
                scope='local_files_only', runtime_tested=False, source=source, target=target,
                inventory_stable=True, summary=summary, evidence=evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Absolute installation folder containing XP3 files')
    parser.add_argument('--workspace', type=Path, required=True, help='Existing absolute scratch folder outside game')
    parser.add_argument('--source', help='Source locale, e.g. ja or zh-CN')
    parser.add_argument('--target', default='en', help='Target locale used for an edit probe')
    parser.add_argument('--kag-unicode', action='store_true',
                        help='Try native UTF-16LE with BOM on unambiguous plain CP932 scripts')
    parser.add_argument('--kunado-shared-picker', action='store_true',
                        help='Include the Kunado language picker shared across all three language slots')
    parser.add_argument('--wee3-music-metadata', action='store_true',
                        help='Include 35 WEE3 music metadata titles, mostly Japanese. Display is unverified.')
    args = parser.parse_args()
    try:
        # Keep all working files on the selected volume. Do not select or run
        # any software found under the input directory.
        report = run(args.game, args.workspace, args.source, args.target,
                     kag_unicode=args.kag_unicode, shared_picker=args.kunado_shared_picker,
                     wee3_music_metadata=args.wee3_music_metadata)
    except (OSError, ValueError, GameAssetError, FormatError):
        print('Trial refused. Check the game folder, source and separate workspace.', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report['plan'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
