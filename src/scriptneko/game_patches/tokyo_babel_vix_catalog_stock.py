# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative installer authoring for the nine exact Tokyo Babel ViX catalogs."""

from plugins.vn_propeller_plain.mpk import CONFIG,HEADER,PropellerMpk
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_shifted_xor import encode,exact
from scriptneko.game_patches.errors import PatchError

from .tokyo_babel_compact_vix_stock_overlay import CATALOG,vix_copies


PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-vix-catalog-stock-v1','1.12.0')
STOCK = {
    'ev.mpk':(653126686,'b5d821a2cca329e58191a8347bbfb842003796e11f509e898bd97b9f6f536f00'),
    'eva.mpk':(1319027302,'39991163e4310f0050f4a1bfb1779166cbac2d1d66ab673a473ce73d9bef3555'),
    'evb.mpk':(10619147,'090288a36de85e40651c3ff1ca398b73aeac0216bf885912d1aeb7c3160cb324'),
    'evc.mpk':(45920021,'4acb55ff1f5f57e87090ddbc3ee2ae76f980e3b7904ad0f3026ba302964582f4'),
    'g.mpk':(104103230,'bd35086326c82ac6c4a964b5a6f0a3ed4db9f4596782a0607fc946c17303b2d6'),
    'i.mpk':(9276471,'e2913deb85c59adf323fe6843dde2df7c94e69978142a41c14358f54344f3958'),
    'im.mpk':(231314534,'8866501d7271db9fd1e26442be9c266f24118a879fe7f9ac43d8cf21e0deef76'),
    's.mpk':(1434493958,'bd9470196253e7a858d81b27be16b358cd98a2eed5c72ebff36d706669fe2230'),
    'sa.mpk':(639987314,'3cdef5ffce873a8c8179718f078153bb9766314764c353ae74a3aa35d53a5fab'),
}
CATALOGS = {
    'ev.mpk':(356,'f20640a51eb28e02bd437c3a6690b47b4638c6457072fb1560baccdafa4ea4ba'),
    'eva.mpk':(83,'49600584bc7e571731a820e9e14e06e1661a61c43520b1dc97c4d8a9ffd2e38f'),
    'evb.mpk':(6,'81ad03895e297997a5a2360e4a1e11a4b7475089a6d2abfac98e037d98ecd10a'),
    'evc.mpk':(13,'50c2028ac0239535dfb3d160ab5a29b1218889ab00365ca92134f2270576bdeb'),
    'g.mpk':(48,'41ebdae44af14e86cef0b618a3f5f300e18a29371ddacc49aabeecce2cdd7378'),
    'i.mpk':(44,'69b79ae172d5f391fae9ec393629e7ce4c51c51ba09976ac6035b56caf5ef57b'),
    'im.mpk':(30,'ef4c5bcf83c9f80e434b19ecad65a7ec591f3546c6200a8964bc07086171956e'),
    's.mpk':(30,'0c8b966596e5f4708ec273f35cd5bbb29c19c884ada978f5e654b4209bfce27b'),
    'sa.mpk':(312,'1ff13e87177675a8d08e3d635e52a067538b6d719e42c727c8af854bc28c0837'),
}


def require(condition,reason='invalid_outputs'):
    if not condition:
        raise PatchError(reason)


def owns(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def bind(item,stamp):
    require(item['name']==item['path'] and STOCK.get(item['name'])==(stamp['size'],stamp['sha256']), 'source_changed')


def validate_plan(profile,plan,extras):
    if not owns(profile):
        return
    rows = plan.get('files', ())
    require(not extras and 0<len(rows)<=len(STOCK) and len({row['name'] for row in rows})==len(rows))
    for row in rows:
        bind(row,row)


def copies(name,original,target,checkpoint):
    archive = PropellerMpk(checkpoint)
    before,after = (archive.inspect(stream,CONFIG) for stream in (original,target))
    rows = tuple(zip(before.members,after.members,strict=True))
    require(all((old.name,old.key)==(new.name,new.key) for old,new in rows))
    prefix_size = before.state.index-HEADER.size
    require(archive.transfer(original,HEADER.size,prefix_size)==archive.transfer(target,HEADER.size,prefix_size))
    changed = [(old,new) for old,new in rows if old.state!=new.state]
    require(len(changed)==1 and changed[0][0].name==CATALOG)
    (old,new), = changed
    require(new.state.position==before.state.index and new.state.position+new.size==after.state.index)
    start,position = old.state.position,new.state.position
    old_vix,new_vix = exact(original,start,old.size),exact(target,position,new.size)
    require(old_vix!=new_vix)
    spans = vix_copies(name,old_vix,new_vix,start,position,baselines=CATALOGS)
    return [(HEADER.size,HEADER.size,prefix_size),*spans]


def write(profile,item,original,target,destination,checkpoint,report):
    require(owns(profile) and item['payload']['algorithm']==ALGORITHM)
    baseline,revised = item['original'],item['output']
    bind(item,baseline)
    check = checkpoint or (lambda:None)
    spans = copies(item['name'],original,target,check)
    result = encode(original,target,destination,baseline['size'],revised['size'],spans,check)
    require(result['original_sha256']==baseline['sha256'],'source_changed')
    require(result['output_sha256']==revised['sha256'] and not result['literal_bytes'],'output_changed')
    report(revised['size'])
    return result
