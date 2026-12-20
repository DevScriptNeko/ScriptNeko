# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent transport for exact Ch.5–8 menu and texture carriers."""

from collections.abc import Mapping
from dataclasses import replace
import re
from struct import pack_into
from types import SimpleNamespace

from plugins.vn_higurashi56_unity import native as mid
from plugins.vn_higurashi78_unity import native as late
from plugins.vn_higurashi_earlier_scene_labels.labels import fields
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError

from plugins.vn_higurashi_later_scene_labels.labels import EDITIONS


PROFILE = re.compile(r'profile_higurashi_later_scene_labels:stock-(577480|668350|1034940|1243670)-(en|ja)-bilingual-menu')
PINS = {
    '577480': ('5.5.3p3', 9860952, '9de84a18aec27ba7e5b6c66eea409a3f948e24d515a14bc8c09fe10590bc6114',
               60491932, '5c2ccca083c16026c801cacd7810b4af44e3764c1da605943a240bd7a7c84a60'),
    '668350': ('5.5.3p3', 9868148, 'b92f3b4937d7172111122eac06ba00270adf512fb2fd1de14f1e57a04b44afa7',
               60491932, '3481777bff0510f9899d9e6b536fc6ba0d25de189a25f2b6b17e0d3cfe35aae2'),
    '1034940': ('5.6.7f1', 9893372, 'ba42b41ad08ba162f7c10ba8470c13f438a87b736e10240fd1d679de77366160',
                79016748, '4b6b70994c409ce54742e1d7ad243d2111a6dbfc9a4dd18a84be9ddcf89676e9'),
    '1243670': ('2017.2.5f1', 9929588, '9aa199ed1c0c752b3d27e03eb3d17b71269f7805551c282d9f9f9cbef3f251ab',
                113646380, 'bd2cbfda21f678d0030f235f1ea1d37d0db44b0b12f49d672d06a3d56bcf043d'),
}
MAX_GROWTH = 64 * 1024**2


def select(profile, item):
    if not isinstance(profile, Mapping):
        return None
    match = PROFILE.fullmatch(str(profile.get('profile_id', '')))
    if match is None or profile.get('version') != '1.0.0' or item['name'] != item['path']:
        return None
    app, language = match.groups()
    asset = f'HigurashiEp0{EDITIONS[app].chapter}_Data/sharedassets0.assets'
    if item['name'] == asset:
        return app, language, False
    if item['name'] == asset + '.resS':
        return app, language, True
    return None


def texture_object(before, after, version, chapter):
    native = mid if chapter in (5, 6) else late
    old = native.describe(before[:73728], version, len(before))
    new = native.describe(after[:73728], version, len(after))
    require(len(before) == len(after), 'invalid_outputs')
    if old.stream_path:
        require(old == replace(new, stream_offset=old.stream_offset) and new.stream_offset > old.stream_offset,
                'invalid_outputs')
        expected = bytearray(before)
        pack_into('<I', expected, old.pixel_offset, new.stream_offset)
        require(expected == after, 'invalid_outputs')
        return
    require(old == new and before[:old.pixel_offset] == after[:old.pixel_offset]
            and before[old.pixel_offset + old.byte_count:] == after[old.pixel_offset + old.byte_count:],
            'invalid_outputs')


def asset_copy(original, target, app, language, stock_size, output_size, checkpoint):
    edition = EDITIONS[app]
    version = PINS[app][0]
    locale = ('en', 'ja').index(language)
    cfg = {'variant': VARIANT, 'unity_version': version}
    codec = SerializedArchiveCodec(SimpleNamespace(check=checkpoint))
    left, right = (codec.inspect(file, cfg) for file in (original, target))
    before, after = left.state, right.state
    require(before.format == after.format == 17 and before.data_offset == after.data_offset
            and (before.size, after.size) == (stock_size, output_size)
            and len(before.records) == len(after.records), 'invalid_outputs')
    projected = bytearray(before.prefix)
    pack_into('>I', projected, 4, output_size)
    appends = []
    for old, new in zip(before.records, after.records, strict=True):
        checkpoint()
        if old == new:
            continue
        require(old == replace(new, relative_offset=old.relative_offset, size=old.size), 'invalid_outputs')
        require(new.relative_offset >= stock_size-before.data_offset and new.size > 0, 'invalid_outputs')
        is_label = old.class_id == 114 and old.path_id in edition.objects
        require(is_label or old.class_id == 28, 'invalid_outputs')
        stock = exact(original, before.data_offset + old.relative_offset, old.size)
        edited = exact(target, after.data_offset + new.relative_offset, new.size)
        if is_label:
            words, revised = fields(stock, edition), fields(edited, edition)
            require(stock[:32] == edited[:32] and words[1-locale] == revised[1-locale]
                    and words[locale] != revised[locale], 'invalid_outputs')
        else:
            texture_object(stock, edited, version, edition.chapter)
        pack_into('<I', projected, old.offset_field, new.relative_offset)
        pack_into('<I', projected, old.size_field, new.size)
        appends.append((new.relative_offset, new.size))
    require(appends and projected == after.prefix, 'invalid_outputs')
    cursor = stock_size - before.data_offset
    for offset, count in sorted(appends):
        padding = (-cursor) % 8
        require(offset == cursor + padding and exact(target, before.data_offset + cursor, padding) == bytes(padding),
                'invalid_outputs')
        cursor = offset + count
    require(before.data_offset + cursor == output_size, 'invalid_outputs')
    return (before.data_offset, before.data_offset, stock_size - before.data_offset)


def write(profile, item, original, target, output, checkpoint=lambda: None):
    chosen = select(profile, item)
    require(chosen is not None, 'invalid_outputs')
    app, language, sidecar = chosen
    _, asset_size, asset_pin, stream_size, stream_pin = PINS[app]
    stock_size, pin = (stream_size, stream_pin) if sidecar else (asset_size, asset_pin)
    require(item['original'] == {'size': stock_size, 'sha256': pin}, 'source_changed')
    expected = item['output']
    size = expected['size']
    require(stock_size < size <= stock_size + MAX_GROWTH, 'invalid_outputs')
    try:
        copy = (0, 0, stock_size) if sidecar else asset_copy(original, target, app, language, stock_size, size, checkpoint)
    except (FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, output, stock_size, size, (copy,), checkpoint)
    require(result['original_sha256'] == pin, 'source_changed')
    require(result['output_sha256'] == expected['sha256'] and result['literal_bytes'] == 0, 'output_changed')
    return result
