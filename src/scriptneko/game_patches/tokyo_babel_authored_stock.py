# SPDX-License-Identifier: GPL-3.0-only
"""Author-side plan binding for the optional Tokyo Babel stock-relative profile."""

from .delta import ALGORITHM
from .delta_shifted_xor import encode
from .errors import PatchError
from .tokyo_babel_authored_stock_spans import copy_spans

PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-authored-source-roles-and-mirror-v1', '1.10.0')
STOCK = {
    'Scenario.mpk': (5685861, 'd78a15a7c57f87ab4a976ccae47154daf17cbe4c55a530d66a958424602623f0'),
    'k.mpk': (316754538, '6382162fdd7dcac67830c25568b70a3ef7b36861b75ea16fbc358f612f1e1418'),
}


def applies(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def bind(row, stamp):
    expected = STOCK.get(row.get('name'))
    if (expected is None or row.get('path') != row.get('name')
            or expected != (stamp.get('size'), stamp.get('sha256'))):
        raise PatchError('source_changed')


def validate_plan(profile, plan):
    if not applies(profile):
        return
    files = plan.get('files')
    if not isinstance(files, list) or not 1 <= len(files) <= len(STOCK):
        raise PatchError('invalid_outputs')
    names = {row['name'] for row in files}
    if len(names) != len(files):
        raise PatchError('invalid_outputs')
    for row in files:
        bind(row, row)


def write(profile, item, original, target, destination, checkpoint, report):
    if not applies(profile) or item['payload']['algorithm'] != ALGORITHM:
        raise PatchError('invalid_outputs')
    baseline, revised = item['original'], item['output']
    bind(item, baseline)
    check = checkpoint or (lambda: None)
    copies = copy_spans(original, target, check)
    result = encode(original, target, destination, baseline['size'], revised['size'], copies, check)
    if result['original_sha256'] != baseline['sha256']:
        raise PatchError('source_changed')
    if result['output_sha256'] != revised['sha256'] or result['literal_bytes']:
        raise PatchError('output_changed')
    report(revised['size'])
    return result
