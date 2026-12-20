# SPDX-License-Identifier: GPL-3.0-only
"""Extend the pinned Katawa English patch route for its small native UI table."""

from hashlib import sha256
import json

from scriptneko.game_patches import short_resize_stock_delta as resize, short_stock_delta as fixed
from scriptneko.game_patches.delta import ALGORITHM, BLOCK
from scriptneko.game_patches.errors import PatchError


IDENTITY=('profile_katawa_shoujo_localization:en-roles-native-raster-ui-build-22296932','1.3.0')
SOURCE='game/ui-strings.rpyc'
CONTRACT='4763eca3fca5a8059481690de904a7b4513b674d03a13c4c7f8c4fd08aaf1565'


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def source_pins(profile):
    if (profile.get('profile_id'),profile.get('version'))!=IDENTITY:
        return None
    sources=profile['sources']
    raw=json.dumps(sources,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
    require(sha256(raw).hexdigest()==CONTRACT)
    return {row['name']:row['sha256'] for row in sources}


def ui_item(profile,item):
    return item['name']==item['path']==SOURCE and source_pins(profile) is not None


def dialect(original,target):
    if original['size']==target['size']:
        return fixed.ALGORITHM
    require(resize.valid_sizes(original['size'],target['size']))
    return resize.ALGORITHM


def resize_required(profile,plan,outputs):
    return any(ui_item(profile,row) and row['size']!=outputs[SOURCE]['size'] for row in plan['files'])


def admits(profile,item):
    pins=source_pins(profile)
    if pins is None:
        return False
    name=item['name']
    require(name==item['path'] and pins.get(name)==item['original']['sha256'])
    return name==SOURCE or min(item['original']['size'],item['output']['size'])>=2*BLOCK


def write(item,original,target,destination,checkpoint,stock_writer=None):
    if item['name']!=SOURCE:
        require(item['payload']['algorithm']==ALGORITHM)
        if stock_writer is None:
            from . import katawa_native_stock as stock_writer
        return stock_writer.write(item,original,target,destination,checkpoint)
    a,b=original.read(),target.read()
    hashes=sha256(a).hexdigest(),sha256(b).hexdigest()
    require(hashes==(item['original']['sha256'],item['output']['sha256']))
    selected=item['payload']['algorithm']
    require(selected==dialect(item['original'],item['output']))
    payload=(resize if selected==resize.ALGORITHM else fixed).encode(a,b)
    destination.write(payload)
    return {'original_sha256':hashes[0],'output_sha256':hashes[1]}
