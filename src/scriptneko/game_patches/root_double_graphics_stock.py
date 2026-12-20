# SPDX-License-Identifier: GPL-3.0-only
"""Exact source bindings for stock-only Root Double static-asset transport."""
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import GameAssetError
from . import root_double_background_stock as background_stock
from plugins.vn_cri_root_double import font_type1
from plugins.vn_cri_iwaihime import type1

PROFILE = ('profile_root_double_native:windows-steam-438130-en-scenario-and-static-art','1.1.0')
CPK = {
    'data/bg.cpk': ('background',3071779872,'fce28f9efd465d9f64beea96c1c055952fc88fb2c22a681b8618fc44809fef0b'),
    'data/bgs.cpk': ('sprite',562837536,'f53cc74b07be7756f1aa8bf33b538695a7cf21ea91baf6f4b50d0c8664b523bd'),
    'data/sys.cpk': ('system',39912355,'abdb7e67796e00972bf261f2764354d9285f85a77a65a38f527838b2a3ca379e'),
}
FONT = {
    'data/font48.xtx': ('root-double-1035581-font48-gray4',9437216,'8d3f00701f9494efa361eecd299ea57f494ceec9dda608fea944c6c16e74891a'),
    'data/font48_eng.xtx': ('root-double-1035581-font48-eng-gray4',294944,'280ac6fe2df7ff2d6cd4eb965cb088c7933712a632a7347020fe32c76c34880c'),
}


def matches(profile, row):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE and row['name'] in CPK.keys() | FONT.keys()


def approved(name, original, result):
    source = CPK.get(name) or FONT.get(name)
    if source is None:
        raise PatchError('invalid_outputs')
    _,old_size,pin = source
    if original != {'size':old_size,'sha256':pin}:
        raise PatchError('source_changed')
    new_size = result['size']
    allowed = new_size==old_size if name in FONT else 64*1024 <= new_size <= old_size+128*1024**2
    if not allowed:
        raise PatchError('invalid_outputs')
    return ALGORITHM


def font_wire(original,target,output,settings,old_size,check):
    stock = exact(original,0,old_size)
    candidate = exact(target,0,old_size)
    shape = font_type1.shape_for({'variant':settings})
    type1.validate(stock,shape)
    type1.validate(candidate,shape)
    if candidate[:32]!=stock[:32] or candidate==stock:
        raise PatchError('invalid_outputs')
    return encode(original,target,output,old_size,old_size,((0,0,32),),check)


def write(profile,row,original,target,output,checkpoint=None,progress=None):
    if not matches(profile,row) or row['name']!=row['path']:
        raise PatchError('invalid_outputs')
    name = row['name']
    old,new = row['original'],row['output']
    if approved(name,old,new)!=row['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda:None)
    if name in CPK:
        result = background_stock.write(original,target,output,CPK[name][0],old['sha256'],new['sha256'],check)
    else:
        try:
            result = font_wire(original,target,output,FONT[name][0],old['size'],check)
        except GameAssetError as error:
            raise PatchError('invalid_outputs') from error
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(old['sha256'],new['sha256'],0):
        raise PatchError('output_changed')
    if progress:
        progress(new['size'])
    return result
