# SPDX-License-Identifier: GPL-3.0-only
"""Prepare the optional exact-stock Death Mark Polish font patch."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_library.paths import open_readonly
from scriptneko.sdk import GameAssetError

from . import exf1_polish_ofl as native
from .death_mark_font_stock import FONT_STOCK

PROFILE = 'profile_death_mark_pc:steam-980830-exf1-polish-fonts', '1.4.0'
PREFIX = 'scriptneko-death-mark-fonts'
DONOR = f'{PREFIX}/noto-sans.ttf'
NOTICE = f'{PREFIX}/ofl.txt'
DONORS = {DONOR: (4 * 1024**2, native.DONOR_SHA), NOTICE: (65536, native.NOTICE_SHA)}
ADDED_BYTES = {
    'resource/fontdata_fontdata01_en.exp': 12174,
    'resource/fontdata_fontdata02_en.exp': 7207,
    'resource/fontdata_fontdata01.exp': 9258,
    'resource/fontdata_fontdata02.exp': 5463,
}


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def admit(plan, outputs, profile, locale, extras):
    selected = matches(profile)
    reserved = any(item['path'].partition('/')[0].casefold() == PREFIX for item in extras)
    if not selected:
        require(not reserved, 'invalid', 'Death Mark font donor files require the optional Polish font profile')
        return {}
    require(tuple(profile.get('source_locales', ())) == ('en',) and locale == 'pl',
            'invalid', 'Select English as source and Polish as target')
    require(len(plan['files']) == len(outputs) == len(FONT_STOCK), 'source_changed',
            'The four exact Steam font sources are required')
    for table in (plan['files'], outputs):
        require({item['name'] for item in table} == FONT_STOCK.keys(), 'source_changed',
                'The four exact Steam font sources are required')
    for item in plan['files']:
        size, sha, _ = FONT_STOCK[item['name']]
        require(item['path'] == item['name'] and (item['size'], item['sha256']) == (size, sha),
                'source_changed', 'An original Death Mark font differs from the exact Steam edition')
    by_name = {item['path']: item for item in extras}
    require(len(extras) == len(DONORS) and by_name.keys() == DONORS.keys(), 'invalid',
            'Choose only the paired Death Mark font and OFL notice')
    for name, (limit, sha) in DONORS.items():
        item = by_name[name]
        require(type(item['size']) is int and 0 < item['size'] <= limit and item['sha256'] == sha,
                'upload_changed', 'The local Noto Sans file or OFL notice differs from the pinned edition')
    return by_name


def read(path, size, sha, checkpoint):
    checkpoint()
    with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as stream:
        data = stream.read(size+1)
    require(len(data) == size and native.digest(data) == sha, 'source_changed', 'A frozen font input changed')
    return data


def mask_ranges(name):
    return tuple(sorted((*FONT_STOCK[name][2], *((16 + 4*code, 20 + 4*code) for code in native.NATIVE.values()))))


def stock_ranges(name):
    last = 0
    for start, end in (*mask_ranges(name), (FONT_STOCK[name][0], FONT_STOCK[name][0])):
        if start > last:
            yield last, last, start-last
        last = end


@contextmanager
def prepare(room, *, profile, plan, outputs, originals, locale, extras, checkpoint):
    selected = admit(plan, outputs, profile, locale, extras)
    font, notice = (read(Path(selected[name]['source']), selected[name]['size'], selected[name]['sha256'], checkpoint)
                    for name in (DONOR, NOTICE))
    with TemporaryDirectory(prefix='sn-death-mark-polish-fonts-', dir=room) as scratch:
        ready = []
        for index, row in enumerate(outputs):
            name = row['name']
            size, sha, spans = FONT_STOCK[name]
            stock = read(originals[name], size, sha, checkpoint)
            original_export = read(row['path'], row['size'], row['sha256'], checkpoint)
            require(len(original_export) == size, 'invalid', 'The existing EXF1 export changed extent')
            last = 0
            for start, end in (*spans, (size, size)):
                require(original_export[last:start] == stock[last:start], 'invalid',
                        'The EXF1 export changed bytes outside the existing mask slots')
                last = end
            try:
                revised, _ = native.prepare(name, stock, native.donor(font, notice))
            except ValueError as error:
                raise GameAssetError('invalid', str(error)) from error
            added = bytearray(revised)
            for start, end in spans:
                added[start:end] = original_export[start:end]
            require(len(added) == size + ADDED_BYTES[name], 'invalid', 'The authorized glyph extent differs')
            output = Path(scratch)/f'{index}.exp'
            output.write_bytes(added)
            ready.append(row | {'path': output, 'size': len(added), 'sha256': native.digest(added)})
            checkpoint()
        yield ready, notice


def write(item, original, target, output, checkpoint):
    from scriptneko.game_patches.delta_shifted_xor import encode
    from scriptneko.game_patches.errors import PatchError

    name = item['name']
    if name not in FONT_STOCK:
        raise PatchError('invalid_outputs')
    size, sha, _ = FONT_STOCK[name]
    if (item['path'] != name or item['original'] != {'size': size, 'sha256': sha}
            or item['output']['size'] != size + ADDED_BYTES[name]):
        raise PatchError('invalid_outputs')
    result = encode(original, target, output, size, item['output']['size'], tuple(stock_ranges(name)), checkpoint)
    if result['original_sha256'] != sha or result['output_sha256'] != item['output']['sha256']:
        raise PatchError('source_changed')
    return result
