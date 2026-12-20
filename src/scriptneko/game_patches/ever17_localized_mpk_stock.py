# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative writing for exact, selected Ever17 non-English MES archives."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.ever17_raw_mpk_stock import require, source_digest
from scriptneko.game_patches.prepared_mpk_delta import inspect
from scriptneko.game_patches.reader import hash_stream

IDENTITIES = {
    'profile_ever17_japanese:japanese-dialogue-and-static-art-build-18121027': 'Data/mes00.mpk',
    'profile_ever17_traditional:traditional-chinese-dialogue-and-static-art-build-18121027': 'Data/mes02.mpk',
}
TABLE = 'ever17_localized_mpk_scope.json'
TABLE_PIN = 'ec5e043089dabf1a760190e27058d2072ae0137b67f79a4b666bbb034f15683f'


@lru_cache(maxsize=1)
def scope():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    require(sha256(raw).hexdigest()==TABLE_PIN)
    result = json.loads(raw)
    require(result.keys()==IDENTITIES.keys())
    for profile, item in result.items():
        require(item['profile']==[profile,'1.0.0'] and item['name']==IDENTITIES[profile]
                and item['stock']['member_count']==64 and 0<len(item['stock']['allowed'])<=64)
    return result


def selected(profile,plan,extras):
    profile_id = profile.get('profile_id')
    if profile_id not in IDENTITIES:
        return None
    expected = scope()[profile_id]
    require(profile.get('version')==expected['profile'][1]
            and source_digest(profile)==expected['source_recipe_sha256'])
    require(not extras and len(plan['files'])==1)
    item, = plan['files']
    require(item['name']==item['path']==expected['name'])
    require(all(item[key]==expected['stock'][key] for key in ('sha256','size')),'source_changed')
    return expected


def write(original,target,destination,item,expected,checkpoint,progress):
    require(item['name']==item['path']==expected['name'])
    stock = expected['stock']
    before,after = item['original'],item['output']
    require(before=={key:stock[key] for key in ('sha256','size')},'source_changed')
    require(hash_stream(original,checkpoint=checkpoint)==before,'source_changed')
    spans = inspect(original,target,before['size'],after['size'],stock,checkpoint)
    result = encode(original,target,destination,before['size'],after['size'],spans,checkpoint=checkpoint)
    require(result['original_sha256']==before['sha256'],'source_changed')
    require(result['output_sha256']==after['sha256'] and result['literal_bytes']==0
            and result['stock_copy_bytes']>0,'output_changed')
    progress(after['size'])
    return result
