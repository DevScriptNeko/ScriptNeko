# SPDX-License-Identifier: GPL-3.0-only
"""Admit only the qualified Clockwork ASF remux and its proven stock extents."""

from contextlib import contextmanager
from hashlib import file_digest, sha256
from json import loads
from pathlib import Path

from scriptneko.game_library.paths import open_readonly

from .game_patch_clockwork_mpeg2 import require


PROFILE = ('profile_clockwork_ley_line:windows-en-ge3-rank-prepared-wmv3-v1', '1.5.0')
FILM = 'movie/opening.wmv'
UPLOAD = 'scriptneko-prepared/clockwork-opening.wmv'
STOCK = {'size': 64545312, 'sha256': '76cc190275de700c64b53aa7257b025ba9c4dba7db70013c6b221ba8f97aa6a1'}
PREPARED = {'size': 66216402, 'sha256': 'da0576efdbc233400fb7bc170f355dde989efddb66776517ff80ecad19fcce9d'}
TABLE_SHA = 'df665032e9147a462ac42d81d6079c55a98af692fba60b9683166d9a5988c3d2'


def identity(row):
    return {name: row[name] for name in ('size', 'sha256')}


def select(plan, extras, profile):
    matches = [row for row in extras if row['path'].casefold() == UPLOAD]
    if not matches:
        return None
    require(len(matches) == 1 and matches[0]['path'] == UPLOAD,
            'Expected one exact Clockwork prepared WMV path', 'conflict')
    require((profile.get('profile_id'), profile.get('version')) == PROFILE,
            'Use the exact Clockwork WMV recipe', 'lineage')
    stock = [row for row in plan['files'] if row['name'] == row['path'] == FILM]
    require(len(stock) == 1 and identity(stock[0]) == STOCK,
            'Clockwork prepared WMV requires captured exact stock', 'lineage')
    require(matches[0]['size'] == PREPARED['size'] and matches[0].get('sha256', PREPARED['sha256']) == PREPARED['sha256'],
            'Clockwork WMV is outside the qualified prepared output')
    return matches[0]


def exact_extents():
    raw = Path(__file__).with_name('clockwork_wmv3_extents.json').read_bytes()
    require(sha256(raw).hexdigest() == TABLE_SHA, 'Clockwork WMV extent catalogue has changed')
    extents = tuple(tuple(item) for item in loads(raw))
    require(len(extents) == 25691 and sum(length for _, _, length in extents) == 62350922,
            'Clockwork WMV extent total differs from the qualified native scope')
    return extents


@contextmanager
def prepare_before(previous, runtime, profile, plan, outputs, originals, extras, scratch, check):
    candidate = select(plan, extras, profile)
    if candidate is not None:
        matches = [row for row in outputs if row['name'] == FILM]
        require(len(matches) == 1 and identity(matches[0]) == STOCK,
                'Clockwork WMV would overwrite a regular native edit', 'conflict')
        original, uploaded = originals[FILM], candidate['source']
        check()
        with (open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as before,
              open_readonly(uploaded.parent, uploaded.name, prevent_changes=True, writable_parents=True) as after):
            require(file_digest(before, 'sha256').hexdigest() == STOCK['sha256'], 'Clockwork WMV stock changed')
            require(file_digest(after, 'sha256').hexdigest() == PREPARED['sha256'], 'Clockwork WMV upload changed')
        replacement = dict(matches[0], path=uploaded, **PREPARED, clockwork_stock_exact_extents=exact_extents())
        outputs = [replacement if row is matches[0] else row for row in outputs]
        extras = [row for row in extras if row is not candidate]
        check()
    with previous(runtime, profile, plan, outputs, originals, extras, scratch, check) as result:
        yield result
