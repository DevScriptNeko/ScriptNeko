# SPDX-License-Identifier: GPL-3.0-only
"""Build stock-relative native deltas for the exact Clockwork static recipe."""
from plugins.vn_softpal.archive import SoftpalPac, VARIANT
from scriptneko.sdk import GameAssetError

from .delta import ALGORITHM, CHUNK
from .errors import PatchError
from .shifted_stock_delta import encode, exact


PROFILE = ('profile_clockwork_ley_line:windows-en-all-static-shared-ge','1.6.0')
SOURCES = {
    'data.pac':'ec6ca05888b04bf4dd54971db30f02ca80df5312e88dfb3ca36da043e793181c',
    'etc.pac':'0e54c330aa4f317ced575ddcfaf6367a711fc0dd6698c12ba42be37863f6163c',
    'mask.pac':'f5caf36f1d62dada39bcee292ad0c7a3b450dacbdffd08c90ea137bb476b023c',
    'sd.pac':'fa628a85b708f1aa6a8c8585633a77957724a499a403dfd1244c4ff4117f23d4',
    'system.pac':'ee1cd207f8a1df7b1679d7df1640d77f04d4c31f730506d3b3975bedac65798d',
    'face.pac':'37d4f8471141233fc50ce29ecfde1b43e2b89df5396960e177a02cbd559ca168',
    'st.pac':'1b8fbd7a2b57d982a64f491b9f8e769f63a4e4727f545052261115b2581ab85a',
    'ev.pac':'fa0d93014b5acb3d853b8430b703c1aafd7d28903126882bb81ba6d10b7744d5',
    'bk.pac':'235a78573454ba9888a246e0bdd8538454302cbd12888b60ef365d9a0fbe297d',
    'rank/a/ley1_exResult_1.png':'421be21c276c22615f905152d8520f53f2915368c8f5964c32522aa432923fc1',
    'rank/b/ley1_exResult_2.png':'b23528a48b4efb39d7493c90d37a75f04239aa624c2f378cadf3c5b28ddecfc4',
}


def applies(profile,item):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    name = item['name']
    if item['path']!=name or item['original']['sha256']!=SOURCES.get(name) or name not in SOURCES:
        raise PatchError('invalid_outputs')
    return True


def same_range(stock,output,before,after,amount,check):
    for offset in range(0,amount,CHUNK):
        check()
        count = min(CHUNK,amount-offset)
        if exact(stock,before+offset,count)!=exact(output,after+offset,count):
            return False
    return True


def native_pac_copies(stock,output,check):
    codec = SoftpalPac()
    config = {'variant':VARIANT,'scenario':False}
    try:
        first = codec.inspect(stock,config).state
        second = codec.inspect(output,config).state
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    if first.header!=second.header or [rec.label for rec in first.records]!=[rec.label for rec in second.records]:
        raise PatchError('invalid_outputs')
    boundary = first.records[0].start
    copies = [(0,0,boundary)] if same_range(stock,output,0,0,boundary,check) else [(0,0,len(first.header))]
    for before,after in zip(first.records,second.records,strict=True):
        if (not before.length or before.length!=after.length
                or not same_range(stock,output,before.start,after.start,before.length,check)):
            continue
        left,right,length = copies[-1]
        if left+length==before.start and right+length==after.start:
            copies[-1] = (left,right,length+before.length)
        else:
            copies.append((before.start,after.start,before.length))
    return tuple(copies)


def write(item,stock,output,wire,checkpoint,progress):
    name = item['name']
    old,new = item['original'],item['output']
    if item['payload']['algorithm']!=ALGORITHM or new['size']>old['size']+128*1024**2:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda:None)
    if name.endswith('.pac'):
        copies = native_pac_copies(stock,output,check)
    else:
        prefix = 33
        if not same_range(stock,output,0,0,prefix,check) or exact(stock,0,8)!=b'\x89PNG\r\n\x1a\n':
            raise PatchError('invalid_outputs')
        copies = ((0,0,prefix),)
    result = encode(stock,output,wire,old['size'],new['size'],copies,check)
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(SOURCES[name],new['sha256'],0):
        raise PatchError('output_changed')
    if progress:
        progress(new['size'])
    return result
