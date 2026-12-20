# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative C/X authorship for Tokyo Babel's cumulative compact profile."""

from plugins.vn_propeller_plain.mpk import CONFIG, HEADER, PropellerMpk
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.tokyo_babel_authored_stock_spans import copy_spans

from . import tokyo_babel_compact_mgr_stock as stock
from .tokyo_babel_compact_vix_stock_overlay import CATALOG, vix_copies


PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-cumulative-chapter-titles-v1', '1.14.0')
STOCK = {'Scenario.mpk': (5685861, 'd78a15a7c57f87ab4a976ccae47154daf17cbe4c55a530d66a958424602623f0'), 'System.mpk': (110779513, '24b1319f9c250faec9342e82d8c8ad02c819c0deb573e92e3f556f8923af7350'), 'a.mpk': (1769302204, '54965ab705803763983eafe0e1020dc021f127afc3f6f4dab728794dc3205c15'), 'bg.mpk': (194483318, 'f3b4f7f50e2074a68c2ebb29fbcb11f778ec21307cf6373001f65bfc77cd910f'), 'bga.mpk': (640186844, '1960c9c50f156de942a9e051b2e7e6402e4311c007848f578586306562136243'), 'bgb.mpk': (37525081, '82d7c1c175bbc9fb4f9334688c40a86ef48bc307c37a4ae50002469aea8b21b6'), 'bgc.mpk': (214057423, '2e0c32852dcbb1af7514de3ce5f7be5b6a4bb51a77d3d4e688a34f8be5fccfc8'), 'c.mpk': (34825706, '9df98a29defa95040bf850231aa3a8358f892808ef1c02f6fc04a35df50446a2'), 'cf.mpk': (19839337, '3046e32c9789833afcfffb5c2a45b84e32f594ff54ebf76e796cd3353a24e278'), 'cm.mpk': (4101453, 'abf55ae5556483d7d4a6421effb9945e8a02ed37e38b965a4a44cf85274d3b54'), 'ef.mpk': (106816289, 'd4b03216a5434db964edc13281736404950642d567e4900877c1e82d6afb4806'), 'ev.mpk': (653126686, 'b5d821a2cca329e58191a8347bbfb842003796e11f509e898bd97b9f6f536f00'), 'eva.mpk': (1319027302, '39991163e4310f0050f4a1bfb1779166cbac2d1d66ab673a473ce73d9bef3555'), 'evb.mpk': (10619147, '090288a36de85e40651c3ff1ca398b73aeac0216bf885912d1aeb7c3160cb324'), 'evc.mpk': (45920021, '4acb55ff1f5f57e87090ddbc3ee2ae76f980e3b7904ad0f3026ba302964582f4'), 'g.mpk': (104103230, 'bd35086326c82ac6c4a964b5a6f0a3ed4db9f4596782a0607fc946c17303b2d6'), 'i.mpk': (9276471, 'e2913deb85c59adf323fe6843dde2df7c94e69978142a41c14358f54344f3958'), 'im.mpk': (231314534, '8866501d7271db9fd1e26442be9c266f24118a879fe7f9ac43d8cf21e0deef76'), 'k.mpk': (316754538, '6382162fdd7dcac67830c25568b70a3ef7b36861b75ea16fbc358f612f1e1418'), 's.mpk': (1434493958, 'bd9470196253e7a858d81b27be16b358cd98a2eed5c72ebff36d706669fe2230'), 'sa.mpk': (639987314, '3cdef5ffce873a8c8179718f078153bb9766314764c353ae74a3aa35d53a5fab'), 'sam.mpk': (14966730, '013e0e3a02120faf008bc9a73e80feeff4ad9bb362479f72cb5cb592e846df7a'), 'sm.mpk': (49463, 'ee803167a9c3b82c15e1f8e9cf9ef844a621a9fe2805097c3e0507a80aa2241d'), 'y.mpk': (172390470, '4342c6a799e5dcd1af92d2a46e73eea32c5b8be2e4e4816008979293c78e91dc')}
CATALOGS = {'ev.mpk': (356, 'f20640a51eb28e02bd437c3a6690b47b4638c6457072fb1560baccdafa4ea4ba'), 'eva.mpk': (83, '49600584bc7e571731a820e9e14e06e1661a61c43520b1dc97c4d8a9ffd2e38f'), 'evb.mpk': (6, '81ad03895e297997a5a2360e4a1e11a4b7475089a6d2abfac98e037d98ecd10a'), 'evc.mpk': (13, '50c2028ac0239535dfb3d160ab5a29b1218889ab00365ca92134f2270576bdeb'), 'g.mpk': (48, '41ebdae44af14e86cef0b618a3f5f300e18a29371ddacc49aabeecce2cdd7378'), 'i.mpk': (44, '69b79ae172d5f391fae9ec393629e7ce4c51c51ba09976ac6035b56caf5ef57b'), 'im.mpk': (30, 'ef4c5bcf83c9f80e434b19ecad65a7ec591f3546c6200a8964bc07086171956e'), 's.mpk': (30, '0c8b966596e5f4708ec273f35cd5bbb29c19c884ada978f5e654b4209bfce27b'), 'sa.mpk': (312, '1ff13e87177675a8d08e3d635e52a067538b6d719e42c727c8af854bc28c0837')}
PLAIN = STOCK.keys() - {'k.mpk','Scenario.mpk'}
require = stock.require


def owns(profile):
    return (profile.get('profile_id'), profile.get('version')) in (PROFILE, ('profile_tokyo_babel_localization:windows-steam-443380-cumulative-visible-labels-v1', '1.15.0'))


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
                (old.name==CATALOG and name in CATALOGS) for old,new in changes))
    stock.contiguous([(new.state.position,new.size) for _,new in changes],original_end,after.state.index)
    result = [(HEADER.size,HEADER.size,prefix)]
    for old,new in changes:
        checkpoint()
        start,position = old.state.position,new.state.position
        before_raw,after_raw = exact(original,start,old.size),exact(target,position,new.size)
        require(before_raw!=after_raw)
        if old.name==CATALOG:
            result.extend(vix_copies(name,before_raw,after_raw,start,position,baselines=CATALOGS))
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
