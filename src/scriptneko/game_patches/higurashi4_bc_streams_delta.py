# SPDX-License-Identifier: GPL-3.0-only
"""Private zero-literal builder route for the pinned Ch.4 compressed texture pairs."""
from contextlib import ExitStack
from pathlib import Path

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError

from . import higurashi4_scene_stock_delta as single
from . import higurashi4_direct_story_delta as direct
from scriptneko.sdk import NativePackageContext

ASSET = 'HigurashiEp04_Data/sharedassets0.assets'
SIDECAR = ASSET + '.resS'
CONFIG = {'variant': 'stock-541f1-v15-textures-v1', 'asset_file': ASSET, 'resource_files': [SIDECAR]}
CONTEXT = NativePackageContext('en', 'pl')


PROFILE=('profile_higurashi4_scene_labels:steam-en-compiled-menu-compressed-streams-stock-relative','1.3.0')
ARCHIVES=(ASSET,SIDECAR)


short_applies = direct.short_applies


def applies(profile,item):
    identity=(profile.get('profile_id'),profile.get('version'))
    if identity in (direct.PROFILE,direct.PROFILE_WITH_SHORT):
        from plugins.vn_higurashi_stock_comments.direct_introductions import STORY_STOCK

        if direct.applies(item,STORY_STOCK):
            return True
    return (identity in (PROFILE,direct.PROFILE,direct.PROFILE_WITH_SHORT)
            and item['name']==item['path'] and item['name'] in (*ARCHIVES,single.STORY))


def checked_open(stack,path):
    if not isinstance(path,Path) or not path.is_absolute():
        raise PatchError('invalid_outputs')
    return stack.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))


def checked_pair(originals,by_name,check):
    from plugins.vn_higurashi4_scene_labels import combined as c
    from . import higurashi4_bc_streams as pair

    codec=c.Combined()
    with ExitStack() as handles:
        immutable={name:checked_open(handles,originals[name]) for name in ARCHIVES}
        targets={name:checked_open(handles,by_name[name]['path']) for name in ARCHIVES}
        old=codec.inspect(immutable,CONFIG,context=CONTEXT)
        new=codec.inspect(targets,CONFIG,context=CONTEXT)
        original_facts={name:(size,pin.hex()) for name,size,pin in old.state.files}
        target_facts={name:(size,pin.hex()) for name,size,pin in new.state.files}
        if (original_facts!={name:single.STOCK[name] for name in ARCHIVES}
                or any(target_facts[name]!=(by_name[name]['size'],by_name[name]['sha256']) for name in ARCHIVES)):
            raise PatchError('source_changed')
        selected={key:scope for key,scope in pair.SLOTS.items()
                  if old.member(key).state.pixel_offset!=new.member(key).state.pixel_offset}
        side,offsets=pair.donor_plans(immutable[c.SIDECAR],targets[c.SIDECAR],old,new,selected,check)
        asset,_=pair.asset_plan(codec,old,new,immutable[c.ASSET],targets[c.ASSET],offsets,selected,
                                require_all=False,check=check)
    return {c.ASSET:asset,c.SIDECAR:side}


def write(item,original,target,output,originals,by_name,check,*,short=False):
    name=item['name']
    if name not in (*ARCHIVES,single.STORY):
        from plugins.vn_higurashi_stock_comments.direct_introductions import DirectIntroductions, STORY_STOCK

        return direct.write(item,original,target,output,check,adapter=DirectIntroductions(),stock=STORY_STOCK,short=short)
    if name==single.STORY:
        return single.write(item,original,target,output,check)
    size,pin=single.STOCK[name]
    if item['original']!={'size':size,'sha256':pin}:
        raise PatchError('source_changed')
    try:
        copies=checked_pair(originals,by_name,check)[name]
    except (AssertionError,FormatError,GameAssetError,ValueError) as error:
        raise PatchError('invalid_outputs') from error
    facts=encode(original,target,output,size,item['output']['size'],copies,checkpoint=check)
    if facts['original_sha256']!=pin or facts['output_sha256']!=item['output']['sha256'] or facts['literal_bytes']:
        raise PatchError('invalid_outputs')
    return facts
