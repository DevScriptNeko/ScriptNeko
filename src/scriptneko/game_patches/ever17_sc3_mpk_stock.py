# SPDX-License-Identifier: GPL-3.0-only
"""Use the existing raw MPK C/X writer for the selected Ever17 SC3 carrier."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.ever17_raw_mpk_stock import require, source_digest
from scriptneko.game_patches.prepared_mpk_delta import inspect
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_ever17_sc3:supplemental-sc3-ui-build-18121027', '1.0.0')
SOURCE = 'Data/script.mpk'
TABLE = 'ever17_sc3_mpk_scope.json'
TABLE_PIN = '49680597bb1e8620111d1f9a3bafd7d8d7b3d3ba58a5c775152c1e5fc43511a8'


@lru_cache(maxsize=1)
def scope():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    require(sha256(raw).hexdigest() == TABLE_PIN)
    result = json.loads(raw)
    require(tuple(result['profile']) == PROFILE and result['name'] == SOURCE
            and result['stock']['member_count'] == 64 and len(result['stock']['allowed']) == 52)
    return result


def selected(profile, plan, extras):
    if profile.get('profile_id') != PROFILE[0]:
        return False
    exact = scope()
    require(profile.get('version') == PROFILE[1] and source_digest(profile) == exact['source_recipe_sha256'])
    require(not extras and len(plan['files']) == 1)
    item, = plan['files']
    require(item['name'] == item['path'] == SOURCE)
    require(all(item[key] == exact['stock'][key] for key in ('sha256', 'size')), 'source_changed')
    return True


def write(original, target, destination, item, checkpoint, progress):
    source = scope()['stock']
    require(item['name'] == item['path'] == SOURCE)
    before, after = item['original'], item['output']
    require(before == {key: source[key] for key in ('sha256', 'size')}, 'source_changed')
    require(hash_stream(original, checkpoint=checkpoint) == before, 'source_changed')
    spans = inspect(original, target, before['size'], after['size'], source, checkpoint)
    result = encode(original, target, destination, before['size'], after['size'], spans, checkpoint=checkpoint)
    require(result['original_sha256'] == before['sha256'], 'source_changed')
    require(result['output_sha256'] == after['sha256'] and result['literal_bytes'] == 0
            and result['stock_copy_bytes'] > 0, 'output_changed')
    progress(after['size'])
    return result
