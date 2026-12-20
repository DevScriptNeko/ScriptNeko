# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for only the qualified Kyoto SYSTEM_EN GBIN tables."""

from hashlib import sha256
from io import BytesIO
import json
from tempfile import TemporaryFile

from plugins.vn_dwpack import archive as dw
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError


IDENTITY = ('profile_hakuoki_kyoto_winds:windows-589530-en-dictionary-and-five-companion-tables','2.14.0')
NAME = 'data/SYSTEM_EN00000.pac'
STOCK = {'size':15_361_956,'sha256':'8d7fc6264372a73b20ce2ed1f6f1dcfb8845b22b13508cc32389376dea66490c'}
SOURCE_PIN = 'bd169912a7eddb526e3bbac52234c1117cfa9ed17cc562b5132b852d0ae1aad1'
PAC = {'variant':dw.VARIANT}
BLOCK = 1024**2


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def selected(profile,plan,outputs,extras):
    if (profile.get('profile_id'), profile.get('version'))!=IDENTITY:
        return False
    definitions = profile['sources']
    require(not extras and len(definitions)==len(plan['files'])==len(outputs)==1)
    original, = plan['files']
    revised, = outputs
    require(original['path']==original['name']==revised['name']==NAME)
    require(sha256(json.dumps(definitions,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
            ==SOURCE_PIN)
    if any(original[key]!=value for key,value in STOCK.items()):
        raise PatchError('source_changed')
    return True


def admitted():
    from plugins.vn_hakuoki_kyoto_dictionary import companion, dictionary

    return {'database/dbdictionary.gbin': (dictionary.KyotoDictionary(),dictionary.CONFIG)} | {
        name:(companion.KyotoCompanionGbin(),{'variant':variant}) for name,variant in companion.PATHS.items()}


def spans(original,target,old_size,new_size,checkpoint):
    require(old_size==STOCK['size'] and old_size < new_size <= old_size+12*BLOCK)
    stock, first, _ = dw.directory(original)
    revised, second, _ = dw.directory(target)
    require(len(stock)==len(revised)==306 and first==second)
    policies = admitted()
    edits, copies, cursor, end = {},[],0,old_size
    for ordinal,(before,after) in enumerate(zip(stock,revised,strict=True)):
        if before==after:
            continue
        checkpoint()
        require(before.name in policies and before.name==after.name and before.record==after.record
                and before.compressed==after.compressed==1 and after.offset==end)
        codec,config = policies[before.name]
        old_native,new_native = dw.member_data(original,before),dw.member_data(target,after)
        baseline,final = (codec.parse(raw,config) for raw in (old_native,new_native))
        pairs = tuple(zip(baseline.units,final.units,strict=True))
        require(all(a.key==b.key for a,b in pairs))
        changes = {a.key:b.source for a,b in pairs if a.source!=b.source}
        require(bool(changes) and codec.render(baseline,changes,config)==new_native)
        copies.append((cursor,cursor,before.record-cursor))
        cursor = before.record+16
        end += after.stored
        edits[f'member-{ordinal:05d}'] = BytesIO(new_native)
    require(bool(edits) and end==new_size)
    copies.append((cursor,cursor,old_size-cursor))
    archive = dw.DwPackArchive()
    with TemporaryFile() as computed:
        archive.rebuild(original,archive.inspect(original,PAC),edits,computed,PAC)
        require(computed.seek(0,2)==new_size)
        for offset in range(0,new_size,BLOCK):
            checkpoint()
            count = min(BLOCK,new_size-offset)
            require(exact(computed,offset,count)==exact(target,offset,count))
    return copies


def write(item,original,target,destination,checkpoint):
    require(item['name']==item['path']==NAME and item['original']==STOCK)
    old,new = STOCK['size'],item['output']['size']
    try:
        copies = spans(original,target,old,new,checkpoint)
    except (FormatError,GameAssetError,ValueError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original,target,destination,old,new,copies,checkpoint)
    if result['literal_bytes'] or result['original_sha256']!=STOCK['sha256'] or result['output_sha256']!=item['output']['sha256']:
        raise PatchError('output_changed')
    return result
