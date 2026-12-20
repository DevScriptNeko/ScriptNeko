# SPDX-License-Identifier: GPL-3.0-only
"""Use the existing stock pipeline for exact Ever17 raw MPK replacements."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.prepared_mpk_delta import inspect


IDENTITY = ('profile_ever17_graphics:english-dialogue-and-static-art-build-18121027', '1.1.0')
CATALOGUE_SHA256 = 'd655e2affc2df7a0223d7b21cb906b33085601283eeebaec5501503ab48aeb40'
TABLE = 'ever17_raw_mpk_scope.json'


def require(condition, diagnostic='invalid_outputs'):
    if not condition:
        raise PatchError(diagnostic)


def source_digest(profile):
    data = json.dumps(profile['sources'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return sha256(data).hexdigest()


@lru_cache(maxsize=1)
def scope():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    require(sha256(raw).hexdigest() == CATALOGUE_SHA256)
    loaded = json.loads(raw)
    require(tuple(loaded['profile']) == IDENTITY and len(loaded['stock']) == 12)
    return loaded


def matches(profile):
    identity = profile.get('profile_id')
    if identity == 'profile_ever17_graphics:english-expanded-glyphs-and-static-art-build-18121027':
        require(profile.get('version') == '1.2.0'
                and source_digest(profile) == 'c04aeb8a8e48cb05c0a3d460a2928217253c6efab36098fc1d071861fbaa52c0')
        return True
    if profile.get('profile_id') != IDENTITY[0]:
        return False
    require(profile.get('version') == IDENTITY[1] and source_digest(profile) == scope()['source_recipe_sha256'])
    return True


def write(original, target, destination, profile, item, checkpoint, progress):
    require(matches(profile))
    name = item['name']
    available = scope()['stock'].get(name)
    require(available is not None and name == item['path'])
    before, after = item['original'], item['output']
    require(before == {key: available[key] for key in ('sha256', 'size')}, 'source_changed')
    spans = inspect(original, target, before['size'], after['size'], available, checkpoint)
    result = encode(original, target, destination, before['size'], after['size'], spans, checkpoint=checkpoint)
    require(result['original_sha256'] == before['sha256'], 'source_changed')
    require(result['output_sha256'] == after['sha256'] and result['literal_bytes'] == 0
            and result['stock_copy_bytes'] > 0, 'output_changed')
    progress(after['size'])
    return result
