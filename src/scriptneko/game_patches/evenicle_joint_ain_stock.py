# SPDX-License-Identifier: GPL-3.0-only
"""Isolated Evenicle 1.7 transport using the active 1.6 stock routes."""
from scriptneko.game_patches import delta
from scriptneko.game_patches import evenicle_static_stock_four as prior
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError

from plugins.vn_alicesoft_system4.afa2 import read, size
from plugins.vn_alicesoft_system4.ain6 import LIMIT
from plugins.vn_alicesoft_system4.evenicle_battle_actors_union import equivalent_text

from plugins.vn_alicesoft_system4.joint_ain_codec import CONFIG, EvenicleJointAin, read_names


PROFILE=('profile_evenicle_localization:windows-steam-955560-en-static-and-independent-dictionary','1.7.0')
GUARDED_PROFILE = ('profile_evenicle_msg1_percent:windows-steam-955560-protected-percent-and-static-art', '1.0.0')
LOG_PROFILE = ('profile_evenicle_msg1_percent:battle-log-templates', '1.1.0')
PHYSICAL_PROFILE = ('profile_evenicle_msg1_percent:explicit-actors-and-physical-branches', '1.2.0')
short_resize_stock_delta=prior.short_resize_stock_delta


def static_identity(profile):
    if (profile.get('profile_id'),profile.get('version')) in (PROFILE, GUARDED_PROFILE, LOG_PROFILE, PHYSICAL_PROFILE):
        return dict(profile,profile_id=prior.PROFILE[0],version=prior.PROFILE[1])
    return profile


def applies(profile,item):
    return prior.applies(static_identity(profile),item)


def algorithm(profile,name,path,original,output):
    return prior.algorithm(static_identity(profile),name,path,original,output)


def required_dialects(profile,plan,outputs):
    return prior.required_dialects(static_identity(profile),plan,outputs)


def write(profile,item,original,target,destination,checkpoint=None):
    identity = profile.get('profile_id'), profile.get('version')
    if identity in (LOG_PROFILE, PHYSICAL_PROFILE) and item.get('name') == prior.EX:
        return write_log(profile, item, original, target, destination, checkpoint)
    if identity not in (PROFILE, GUARDED_PROFILE, LOG_PROFILE, PHYSICAL_PROFILE) or item.get('name')!=prior.AIN:
        return prior.write(static_identity(profile),item,original,target,destination,checkpoint)
    require(applies(profile,item),'invalid_outputs')
    check=checkpoint or (lambda:None)
    kind=algorithm(profile,item['name'],item['path'],item['original'],item['output'])
    old_length,pin=prior.STOCKS[prior.AIN]
    new_length=item['output']['size']
    require(size(original)==old_length,'source_changed')
    require(0<new_length<=LIMIT and size(target)==new_length,'output_changed')
    require(kind==item['payload']['algorithm']==delta.ALGORITHM,'invalid_outputs')
    old,new=read(original,0,old_length),read(target,0,new_length)
    try:
        if identity == PHYSICAL_PROFILE:
            from plugins.resource_evenicle_msg1_percent.actors import ScriptActors, OPTIONS
            adapter, config = ScriptActors(), OPTIONS
        elif identity in (GUARDED_PROFILE, LOG_PROFILE):
            adapter, config = guarded_codec()
        else:
            adapter, config = EvenicleJointAin(), CONFIG
        equivalent_text(adapter,old,new,config)
        require(read_names(old)==read_names(new),'output_changed')
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    prefix=prior.shared_prefix(old,new)
    suffix=prior.shared_suffix(old,new,prefix)
    require(prefix>=4 and old!=new,'output_changed')
    copies=[(0,0,prefix)]
    if suffix:
        copies.append((old_length-suffix,new_length-suffix,suffix))
    result=encode(original,target,destination,old_length,new_length,copies,check)
    require(result['original_sha256']==pin,'source_changed')
    require(result['output_sha256']==item['output']['sha256'] and result['literal_bytes']==0,'output_changed')
    return result


def guarded_codec():
    from plugins.resource_evenicle_msg1_percent.plugin import GuardedEvenicle, CONFIG

    return GuardedEvenicle(), CONFIG


def write_log(profile, item, original, target, destination, checkpoint):
    from hashlib import sha256
    if (profile.get('profile_id'), profile.get('version')) == PHYSICAL_PROFILE:
        from plugins.resource_evenicle_msg1_percent.physical import NativeLog, OPTIONS
    else:
        from plugins.resource_evenicle_msg1_percent.battle_log import NativeLog, OPTIONS

    require(applies(profile, item), 'invalid_outputs')
    check = checkpoint or (lambda: None)
    check()
    algo = algorithm(profile, prior.EX, item['path'], item['original'], item['output'])
    old_length, pin = prior.STOCKS[prior.EX]
    new_length = item['output']['size']
    require(item['payload']['algorithm'] == algo, 'invalid_outputs')
    require(size(original) == old_length, 'source_changed')
    require(0 < new_length <= prior.EX_LIMIT + 32 and size(target) == new_length, 'output_changed')
    old, new = read(original, 0, old_length), read(target, 0, new_length)
    require(sha256(old).hexdigest() == pin, 'source_changed')
    require(old != new and sha256(new).hexdigest() == item['output']['sha256'], 'output_changed')
    try:
        equivalent_text(NativeLog(), old, new, OPTIONS)
    except (FormatError, GameAssetError) as error:
        raise PatchError('output_changed') from error
    check()
    if algo in prior.SHORT_CODECS:
        wire = prior.SHORT_CODECS[algo].encode(old, new)
        require(destination.write(wire) == len(wire), 'invalid_outputs')
        return dict(original_sha256=pin, output_sha256=item['output']['sha256'],
                    stock_copy_bytes=0, stock_xor_bytes=new_length, literal_bytes=0)
    require(algo == delta.ALGORITHM, 'invalid_outputs')
    proof = prior.balanced(original, target, destination, old_length, new_length, check)
    require(proof['original_sha256'] == pin, 'source_changed')
    require(proof['output_sha256'] == item['output']['sha256'] and not proof['literal_bytes'], 'output_changed')
    return proof
