# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative payloads for the three exact Ch.7 and Ch.8 menu tables."""

from collections.abc import Mapping
from hashlib import sha256
import re

from plugins.vn_mgscript.interface import MGScriptInterface
from scriptneko.game_patches import short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError


PROFILE = re.compile(r'profile_higurashi_later_scene_labels:stock-(1034940|1243670)-(en|ja)-bilingual-menu')
TABLES = {
    '1034940': {
        'HigurashiEp07_Data/StreamingAssets/Data/tips.txt': (
            'tips', 1831, '606e5e22852d51d553255a4abee0b7d482263fd9f2125d736b9c6fdb40165a71'),
    },
    '1243670': {
        'HigurashiEp08_Data/StreamingAssets/Data/tips.txt': (
            'tips', 168, '83eaf8477a6fbdd20b5cb21e275903e24244d2241ca7c419f1810df82dd80592'),
        'HigurashiEp08_Data/StreamingAssets/Data/fragmentdata.txt': (
            'fragments', 16363, '65f82e3a68cd78110308d608ae9535321cab1a8471ac887bcd5f3326755bbbc0'),
    },
}


def select(profile, item):
    if not isinstance(profile, Mapping) or profile.get('version') != '1.0.0' or item['name'] != item['path']:
        return None
    match = PROFILE.fullmatch(str(profile.get('profile_id', '')))
    if match and (record := TABLES[match[1]].get(item['name'])):
        return match[2], record
    return None


def verify_table(before, after, table, language):
    codec = MGScriptInterface()
    config = {'table': table, 'language': language}
    alternate = {**config, 'language': 'ja' if language == 'en' else 'en'}
    try:
        first = codec.parse(before, config)
        second = codec.parse(after, config)
        require(tuple(unit.key for unit in first.units) == tuple(unit.key for unit in second.units), 'invalid_outputs')
        changes = {old.key: new.source for old, new in zip(first.units, second.units, strict=True)
                   if old.source != new.source}
        require(changes and codec.render(first, changes, config) == after, 'invalid_outputs')
        require(codec.parse(before, alternate).units == codec.parse(after, alternate).units, 'invalid_outputs')
    except FormatError as error:
        raise PatchError('invalid_outputs') from error


def encode(profile, item, stock, revised):
    chosen = select(profile, item)
    require(chosen is not None, 'invalid_outputs')
    language, (table, size, pin) = chosen
    require(item['original'] == {'size': size, 'sha256': pin} and len(stock) == size
            and sha256(stock).hexdigest() == pin, 'source_changed')
    require(item['output'] == {'size': len(revised), 'sha256': sha256(revised).hexdigest()}, 'output_changed')
    require(len(revised) == size or short_resize_stock_delta.valid_sizes(size, len(revised)), 'invalid_outputs')
    verify_table(stock, revised, table, language)
    transport = short_stock_delta if len(revised) == size else short_resize_stock_delta
    return transport.ALGORITHM, transport.encode(stock, revised)
