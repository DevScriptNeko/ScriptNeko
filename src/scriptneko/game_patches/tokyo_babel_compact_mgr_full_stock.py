# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative C/X authorship for Tokyo Babel's cumulative compact profile."""

from plugins.vn_propeller_plain.mpk import CONFIG, HEADER, PropellerMpk
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.tokyo_babel_authored_stock_spans import copy_spans

from . import tokyo_babel_compact_mgr_stock as stock
from .tokyo_babel_compact_vix_stock_overlay import BASELINES, CATALOG, vix_copies


PROFILE = stock.PROFILE
STOCK = stock.STOCK | {
    's.mpk': (1434493958, 'bd9470196253e7a858d81b27be16b358cd98a2eed5c72ebff36d706669fe2230'),
    'sa.mpk': (639987314, '3cdef5ffce873a8c8179718f078153bb9766314764c353ae74a3aa35d53a5fab'),
    'Scenario.mpk': (5685861, 'd78a15a7c57f87ab4a976ccae47154daf17cbe4c55a530d66a958424602623f0'),
}
PLAIN = frozenset(('a.mpk','s.mpk','sa.mpk'))
require = stock.require
owns = stock.owns


def bind(item,stamp):
    require(item['name']==item['path'] and STOCK.get(item['name'])==(stamp['size'],stamp['sha256']), 'source_changed')


def validate_plan(profile,plan,extras):
    if not owns(profile):
        return
    rows = plan.get('files', ())
    require(not extras and 0<len(rows)<=len(STOCK) and len({row['name'] for row in rows})==len(rows))
    for row in rows:
        bind(row,row)


def plain_copies(name,original,target,checkpoint):
    archive = PropellerMpk(checkpoint)
    before,after = (archive.inspect(stream,CONFIG) for stream in (original,target))
    members = tuple(zip(before.members,after.members,strict=True))
    require(all((old.name,old.key)==(new.name,new.key) for old,new in members))
    original_end = before.state.index
    prefix = original_end-HEADER.size
    require(archive.transfer(original,HEADER.size,prefix)==archive.transfer(target,HEADER.size,prefix))
    changes = sorted(((old,new) for old,new in members if old.state!=new.state),key=lambda pair:pair[1].state.position)
    require(changes and all(old.name.endswith('.mgr') or
                (old.name==CATALOG and name in BASELINES) for old,new in changes))
    stock.contiguous([(new.state.position,new.size) for _,new in changes],original_end,after.state.index)
    result = [(HEADER.size,HEADER.size,prefix)]
    for old,new in changes:
        checkpoint()
        start,position = old.state.position,new.state.position
        before_raw,after_raw = exact(original,start,old.size),exact(target,position,new.size)
        require(before_raw!=after_raw)
        if old.name==CATALOG:
            result.extend(vix_copies(name,before_raw,after_raw,start,position))
        else:
            result.extend(stock.mgr_copies(before_raw,after_raw,start,position))
    return result


def write(profile,item,original,target,destination,checkpoint,report):
    name = item['name']
    require(owns(profile) and item['payload']['algorithm']==ALGORITHM)
    baseline,revised = item['original'],item['output']
    bind(item,baseline)
    check = checkpoint or (lambda: None)
    if name in PLAIN:
        matches = plain_copies(name,original,target,check)
    elif name=='k.mpk':
        matches = stock.copies(name,original,target,check)
    else:
        require(name=='Scenario.mpk')
        matches = copy_spans(original,target,check)
    result = encode(original,target,destination,baseline['size'],revised['size'],matches,check)
    require(result['original_sha256']==baseline['sha256'],'source_changed')
    require(result['output_sha256']==revised['sha256'] and not result['literal_bytes'],'output_changed')
    report(revised['size'])
    return result
