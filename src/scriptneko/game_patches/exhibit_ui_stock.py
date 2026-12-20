# SPDX-License-Identifier: GPL-3.0-only
"""Issuer guard for three fixed-size Princess Evangile W Happiness UI carriers."""

from hashlib import sha256

from scriptneko.formats import FormatError

from . import short_stock_delta
from .errors import PatchError


PROFILE = ('profile_exhibit_wh_clear:windows-steam-632710-ui-en-v1', '1.0.0')
TABLE = 'vn_exhibit_clear:plaintext-menu-tables'
CAPTIONS = 'vn_exhibit_clear:windows-resource-captions'
CARRIERS = {
    'ExHIBIT.EN': (7522, '93832e15743aad4d2d4653bd1f05149c16ea5fa15b147d6877ba8c5b3bc0453d', TABLE, 130),
    'RESIDENT.EN': (1206, 'bfbbfe0735ccad1af0c4869717b31a3ca6dd47dca3049fa4b9969e5668ba4565', TABLE, 7),
    'lang_en.dll': (47616, '771e20ad231911c34a6f50f551b70c9ee2879daf467530e92c9f62b8e53f3700', CAPTIONS, 348),
}


def selected(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def config(name):
    if name == 'lang_en.dll':
        return {'variant':'exhibit-w-happiness-language-en-win32-literal-captions-v1'}
    return {'carrier':name}


def validate_plan(plan, extras, formats):
    if extras or formats is None:
        raise PatchError('invalid_outputs')
    files = plan.get('files', [])
    if len(files) != len(CARRIERS) or {row.get('name') for row in files} != CARRIERS.keys():
        raise PatchError('invalid_outputs')
    for row in files:
        name = row['name']
        size, stock, _, _ = CARRIERS[name]
        if row.get('path') != name or (row.get('size'), row.get('sha256')) != (size, stock):
            raise PatchError('invalid_outputs')


def encode(item, original, target, output, formats, *, checkpoint=None, progress=None):
    name = item['name']
    size, stock_pin, format_id, units = CARRIERS[name]
    if item['path'] != name or item['original']['size'] != size or item['output']['size'] != size:
        raise PatchError('invalid_outputs')
    if checkpoint:
        checkpoint()
    stock = original.read(size+1)
    revised = target.read(size+1)
    if len(stock) != size or sha256(stock).hexdigest() != stock_pin:
        raise PatchError('source_changed')
    revised_pin = sha256(revised).hexdigest()
    if len(revised) != size or revised_pin != item['output']['sha256']:
        raise PatchError('output_changed')
    adapter = formats.get(format_id)
    try:
        before = adapter.parse(stock,config(name))
        after = adapter.parse(revised,config(name))
        expected = {record.key:record.source for record in after.units}
        if (len(expected) != units or [record.key for record in after.units] != [record.key for record in before.units]
                or any(record.speaker is not None for record in after.units)
                or adapter.render(before,expected,config(name)) != revised):
            raise PatchError('output_changed')
    except FormatError as error:
        raise PatchError('output_changed') from error
    if checkpoint:
        checkpoint()
    output.write(short_stock_delta.encode(stock,revised))
    if progress:
        progress(size)
    return {'original_sha256':stock_pin,'output_sha256':revised_pin}
