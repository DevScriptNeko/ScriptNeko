# SPDX-License-Identifier: GPL-3.0-only
"""Consume authorized Tokyo Babel label and PNG uploads, never a replacement EXE."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_patches.tokyo_pe_author import EXE, ICONS, PROFILE, STOCK, edit, require
from scriptneko.game_patches.tokyo_pe_tabs import TAB_PROFILES
from scriptneko.sdk import GameAssetError

from .game_patch_cinderella_compact import checked_copy, evidence


PREFIX = 'scriptneko-tokyo-pe'
LABEL_PATH = PREFIX + '/windows-labels.json'
TAB_PATH = PREFIX + '/configuration-tabs.json'
ICON_PATHS = {PREFIX + '/icons/' + name: name for name in ICONS}
SCENARIO = 'd78a15a7c57f87ab4a976ccae47154daf17cbe4c55a530d66a958424602623f0'
LIMITS = {LABEL_PATH: 4096, TAB_PATH: 1024} | dict.fromkeys(ICON_PATHS, 32768)


def declarations(plan, extras):
    captured = {row['name']: evidence(row) for row in plan['files'] if row['name'] == row['path']}
    chosen = {}
    for row in extras:
        path = row['path']
        if captured.get('Scenario.mpk', {}).get('sha256') == SCENARIO:
            require(path.casefold() != EXE, 'Use the authorized Tokyo Babel template and icon inputs', 'conflict')
        if path.split('/', 1)[0].casefold() != PREFIX:
            continue
        require(path in LIMITS and path not in chosen, 'Use unique Tokyo Babel Windows resource inputs', 'conflict')
        require(0 < row['size'] <= LIMITS[path], 'The Tokyo Babel Windows resource input exceeds its limit', 'limit')
        require(captured.get(EXE) == STOCK, 'Capture the exact unsigned Tokyo Babel executable', 'lineage')
        chosen[path] = row
    return chosen


def labels(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('duplicate key')
        return result

    try:
        return json.loads(raw.decode('utf-8', 'strict'), object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise GameAssetError('invalid', 'Supply a unique-key UTF-8 Tokyo Babel template object') from error


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen = declarations(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    identity = (profile['profile_id'], profile['version'])
    require(identity == PROFILE or identity in TAB_PROFILES, 'Select the Tokyo Babel Windows resource recipe', 'lineage')
    require(TAB_PATH not in chosen or identity in TAB_PROFILES,
            'Select the Tokyo Babel configuration tab recipe for these captions', 'lineage')
    available = {row['name']: row for row in outputs}
    require(EXE in originals and EXE in available and evidence(available[EXE]) == STOCK,
            'The authored Windows resources conflict with the normal native export', 'conflict')
    with TemporaryDirectory(dir=scratch, prefix='sn-tokyo-pe-author-') as directory:
        root = Path(directory)
        original = root / 'stock.bin'
        checked_copy(originals[EXE], original, STOCK, STOCK['size'], check, code='source_changed')
        selected, icons, tabs = {}, {}, None
        for index, (path, row) in enumerate(chosen.items()):
            target = root / f'input-{index}'
            checked_copy(row['source'], target, evidence(row), LIMITS[path], check, code='upload_changed')
            raw = target.read_bytes()
            if path == LABEL_PATH:
                selected = labels(raw)
            elif path == TAB_PATH:
                tabs = labels(raw)
            else:
                icons[ICON_PATHS[path]] = raw
        require(TAB_PATH not in chosen or type(tabs) is dict,
                'Supply a unique-key Tokyo Babel configuration tab object')
        authored = edit(original.read_bytes(), selected, icons, tabs=tabs)
        target = root / 'out.bin'
        target.write_bytes(authored)
        changed = dict(available[EXE], path=target, size=len(authored), sha256=sha256(authored).hexdigest())
        yield [changed if row['name'] == EXE else row for row in outputs], [row for row in extras if row['path'] not in chosen]


@contextmanager
def prepare_after(before, runtime, fatal_en, fault_one, iwaihime, profile, plan, outputs, originals, extras, scratch, check):
    with before(runtime, fatal_en, fault_one, iwaihime, profile, plan, outputs, originals, extras, scratch, check) as (merged, pending):
        with prepare(profile, plan, merged, originals, pending, scratch, check) as result:
            yield result
