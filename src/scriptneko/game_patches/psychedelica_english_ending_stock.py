# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-only dispatch for the two exact English story, TEX and ending samples."""

from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches import black_butterfly_zh_hans_stock as common
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.errors import PatchError


TABLE = Path(__file__).with_name('english_ending_stock_pins.json')
TABLE_SHA256 = '20bf3baafcef7a517168295047bf895cdcb39173caa09be414608a9d3e8d628a'  # Set by the detached source-draft generator after freezing stock fingerprints.
STORY = 'Data/ENG/Script/Script.pck'
SCOPE = {
    'profile_psychedelica_black_butterfly_localization:windows-steam-865820-english-prepared-ending':
        ('865820', 'stsc4', 'Data/ENG/Menu/GA_BGM_Parts.tex', 'Data/Movie/end1.movie', 92),
    'profile_psychedelica_ashen_hawk_localization:windows-steam-865830-english-prepared-ending':
        ('865830', 'stsc7', 'Data/ENG/Menu/ADV_Parts.tex', 'Data/ENG/Movie/end1.movie', 88),
}


def selected(profile, plan, outputs, extras):
    scope = SCOPE.get(profile.get('profile_id'))
    if scope is None or profile.get('version') != '2.1.0':
        return None
    app_id, dialect, texture, movie, count = scope
    config = TABLE.read_bytes()
    if len(config) > 64 * 1024 or sha256(config).hexdigest() != TABLE_SHA256:
        raise PatchError('invalid_outputs')
    stock = {name: tuple(pin) for name, pin in json.loads(config)[app_id].items()}
    records = plan['files']
    deliveries = {row['name']: row for row in outputs}
    if (extras or tuple(profile.get('source_locales', ())) != ('en',)
            or not len(deliveries) == len(records) == len(outputs) == len(stock) == count
            or set(deliveries) != set(stock) or {row['name'] for row in records} != set(stock)):
        raise PatchError('invalid_outputs')
    allowed = {STORY: 16 * 1024**2, texture: 16 * 1024**2, movie: stock[movie][0]}
    for row in records:
        name = row['name']
        if row['path'] != name or common.pin(row) != stock[name]:
            raise PatchError('source_changed')
        delivery = deliveries[name]
        path = delivery['path']
        suffix = tuple(name.split('/'))
        is_movie = name == movie and isinstance(path, Path) and path.name == 'verified.movie'
        if not isinstance(path, Path) or not path.is_absolute() or (not is_movie and path.parts[-len(suffix):] != suffix):
            raise PatchError('invalid_outputs')
        if common.pin(delivery) != stock[name] and (name not in allowed or not 2 * BLOCK <= delivery['size'] <= allowed[name]):
            raise PatchError('invalid_outputs')
    return {'native': {STORY: allowed[STORY], texture: allowed[texture]}, 'texture': texture, 'stock': stock,
            'dialect': dialect, 'movie': movie}


def write(scope, item, original, target, output, checkpoint):
    return common.write(item, original, target, output, checkpoint, stock=scope['stock'],
                        output_limits=scope['native'], graphic=scope['texture'], story=STORY,
                        font=None, story_dialect=scope['dialect'])
