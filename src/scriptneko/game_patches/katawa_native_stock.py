# SPDX-License-Identifier: GPL-3.0-only
"""Use stock-relative delivery for exact Katawa English native carrier edits."""

from hashlib import sha256
import json

from plugins.vn_renpy_container.archive import PY2_VARIANT, RPA3Python2ArchiveCodec
from scriptneko.game_patches.analogue_rpa_stock_delta import validate_header
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact


IDENTITY = ('profile_katawa_shoujo_localization:english-authored-characters-native-raster-build-22296932','1.2.0')
SOURCE_SHA256 = 'a09ed903805e673fe28215e775ecbd6a13bf3c257d85f9262027fb5ad65d299d'
RPA = frozenset(('game/data.rpa','game/lang-pl.rpa'))


def require(value):
    if not value:
        raise PatchError('invalid_outputs')


def admitted(profile,item):
    if (profile.get('profile_id'),profile.get('version'))!=IDENTITY:
        return False
    sources=profile['sources']
    raw=json.dumps(sources,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    require(sha256(raw).hexdigest()==SOURCE_SHA256)
    declared={source['name']:source['sha256'] for source in sources}
    name=item['name']
    require(item['path']==name and declared.get(name)==item['original']['sha256'])
    # The standard installer keeps its established delta fallback for short carriers.
    return min(item['original']['size'],item['output']['size'])>=2*BLOCK


def append_spans(original,target,old_size,new_size):
    options={'variant':PY2_VARIANT}
    archive=RPA3Python2ArchiveCodec()
    before,next=(archive.inspect(binary,options) for binary in (original,target))
    require([(row.key,row.name) for row in before.members]==[(row.key,row.name) for row in next.members])
    for stock,edited in zip(before.members,next.members,strict=True):
        if (stock.state.offset,stock.size)!=(edited.state.offset,edited.size):
            require(stock.name.lower().endswith(('.png','.jpg')) and edited.state.offset>=old_size)
    old_head,new_head=(exact(binary,0,34) for binary in (original,target))
    validate_header(old_head,new_head,old_size,new_size)
    for at in range(34,old_size,1024**2):
        count=min(1024**2,old_size-at)
        require(exact(original,at,count)==exact(target,at,count))
    return [(34,34,old_size-34)]


def aligned_spans(original,target,old_size,new_size):
    matching=[(at,at,BLOCK) for at in range(0,min(old_size,new_size)-BLOCK+1,BLOCK)
              if exact(original,at,BLOCK)==exact(target,at,BLOCK)]
    if matching:
        return matching
    # A stable PNG signature or RPYC compression prefix provides a narrow
    # stock anchor even when changed encoding shifts every complete block.
    require(exact(original,0,1)==exact(target,0,1))
    return [(0,0,1)]


def write(item,original,target,destination,checkpoint):
    before,after=item['original']['size'],item['output']['size']
    select=append_spans if item['name'] in RPA else aligned_spans
    return encode(original,target,destination,before,after,select(original,target,before,after),checkpoint)
