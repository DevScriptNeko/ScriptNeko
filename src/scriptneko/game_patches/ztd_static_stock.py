# SPDX-License-Identifier: GPL-3.0-only
"""Use local stock bytes to deliver the exact cumulative English CFSI archive."""
from plugins.vn_zero_escape_cfsi.archive import directory
from scriptneko.sdk import GameAssetError

from .delta import ALGORITHM,CHUNK
from .errors import PatchError
from .shifted_stock_delta import encode,exact


PROFILE = ('profile_zero_time_dilemma:windows-311240-en-cumulative-static','1.5.0')
CARRIER = '00000000.cfsi'
STOCK = 'e8d48f297e82ffe06df358e4f0dbf3f347b7efe76f3ed2fdab70e96e04860bb1'
STOCK_SIZE = 1172628832


def applies(profile,item):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    if (item['name']!=CARRIER or item['path']!=CARRIER
            or item['original']!={'sha256':STOCK,'size':STOCK_SIZE}):
        raise PatchError('invalid_outputs')
    return True


def spans(original,target,limit,check):
    try:
        before,base,_ = directory(original)
        after,next_base,_ = directory(target)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    if (base!=next_base or [(r.name,r.record) for r in before]!=[(r.name,r.record) for r in after]):
        raise PatchError('invalid_outputs')
    edits = []
    for stock,edited in zip(before,after,strict=True):
        if (stock.offset,stock.size)==(edited.offset,edited.size):
            continue
        permitted = (stock.name.casefold().endswith(('.dds','.png','.bft'))
                     or stock.name=='locale/us.mo' or stock.name.startswith('locale/s') and stock.name.endswith('.bin'))
        if not permitted or not STOCK_SIZE<=base+edited.offset<=limit-edited.size:
            raise PatchError('invalid_outputs')
        edits.append(stock.record)
    prev = 0
    copies = []
    for offset in sorted(edits):
        if offset>prev:
            copies.append((prev,prev,offset-prev))
        prev = offset+8
    if not edits or not prev<=base<=STOCK_SIZE:
        raise PatchError('invalid_outputs')
    copies.append((prev,prev,STOCK_SIZE-prev))
    for left,right,length in copies:
        for offset in range(0,length,CHUNK):
            check()
            count = min(CHUNK,length-offset)
            if exact(original,left+offset,count)!=exact(target,right+offset,count):
                raise PatchError('output_changed')
    return tuple(copies)


def write(item,original,target,wire,checkpoint,progress):
    updated = item['output']
    if item['payload']['algorithm']!=ALGORITHM or not STOCK_SIZE<updated['size']<=STOCK_SIZE+256*1024**2:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda:None)
    copies = spans(original,target,updated['size'],check)
    delta = encode(original,target,wire,STOCK_SIZE,updated['size'],copies,check)
    if (delta['original_sha256'],delta['output_sha256'],delta['literal_bytes'])!=(STOCK,updated['sha256'],0):
        raise PatchError('output_changed')
    if progress:
        progress(updated['size'])
    return delta
