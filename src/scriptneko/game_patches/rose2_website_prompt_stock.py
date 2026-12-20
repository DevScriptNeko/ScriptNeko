# SPDX-License-Identifier: GPL-3.0-only
"""Bound the paired Rose2 website patch to exact stock and verified new scripts."""

from hashlib import sha256
from pathlib import Path

from scriptneko.game_library.paths import open_readonly
from scriptneko.sdk import FormatError

from . import short_resize_stock_delta, short_stock_delta
from .errors import PatchError


PROFILE = ('profile_rose_guns_days_s2_paired_website:windows-steam-4514210-shared-website-prompt', '1.0.0')
COMPILED = 'RGD/script/compiled/title.nsp'
LOOSE = 'RGD/script/title.txt'
STOCK = {
    COMPILED: {'size': 29545, 'sha256': 'dd30612757f059e2c79b3a1fb59bb74bbfd2b669842b8888a50c7085a6741901'},
    LOOSE: {'size': 29228, 'sha256': '4c26b994454eadcfc107ef99bedd4abd35950b9d25284c97b13d55fa1600cc31'},
}
BOUND = 32 * 1024


def require(condition, reason):
    if not condition:
        raise PatchError(reason)


def checked_bytes(stream, witness, reason):
    stream.seek(0)
    raw = stream.read(witness['size'] + 1)
    require(len(raw) == witness['size'] and sha256(raw).hexdigest() == witness['sha256'], reason)
    return raw


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    rows = plan['files']
    require(not extras and len(rows) == 2 and {row['name'] for row in rows} == STOCK.keys(), 'invalid_outputs')
    targets = {}
    for row in rows:
        path = row['name']
        require(row['path'] == path and {k: row[k] for k in ('size', 'sha256')} == STOCK[path], 'source_changed')
        result = outputs[path]
        require(type(result['size']) is int and 0 < result['size'] <= BOUND and result['sha256'] != STOCK[path]['sha256'], 'invalid_outputs')
        target = Path(result['path']).absolute()
        with open_readonly(target.parent, target.name, prevent_changes=True, writable_parents=True) as stream:
            targets[path] = checked_bytes(stream, result, 'output_changed')
    from plugins.vn_nscript_nsp.rose2_website_prompt import inspect_pair

    try:
        inspect_pair(targets[COMPILED], targets[LOOSE])
    except FormatError as error:
        raise PatchError('output_changed') from error
    return True


def dialect(original, output):
    return short_stock_delta if original['size'] == output['size'] else short_resize_stock_delta


def algorithm(name, path, original, output):
    require(name == path and original == STOCK.get(name) and original != output
            and type(output['size']) is int and 0 < output['size'] <= BOUND, 'invalid_outputs')
    return dialect(original, output).ALGORITHM


def write(item, original, target, destination, checkpoint, report):
    before, after = item['original'], item['output']
    codec = dialect(before, after)
    require(item['payload']['algorithm'] == algorithm(item['name'], item['path'], before, after), 'invalid_outputs')
    if checkpoint:
        checkpoint()
    source = checked_bytes(original, before, 'source_changed')
    output = checked_bytes(target, after, 'output_changed')
    payload = codec.encode(source, output)
    require(destination.write(payload) == len(payload), 'invalid_outputs')
    if report:
        report(after['size'])
    return {'original_sha256': before['sha256'], 'output_sha256': after['sha256'], 'literal_bytes': 0}
