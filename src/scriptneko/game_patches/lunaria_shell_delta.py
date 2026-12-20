# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only C/X packaging for the exact LUNARiA manual Windows icon option."""
from hashlib import sha256
from io import BytesIO

from scriptneko.game_assets.contracts import GameAssetError
from . import delta_shifted_xor
from .delta import ALGORITHM, BLOCK, _check
from .errors import PatchError


PROFILE=('profile_lunaria_windows_shell:steam-2983260-exact-windows-icons','1.0.0')
NAME='LUNARiA.exe'
SIZE=15608392
PIN='9743e6ac7713bdac04e4fd0b23e3352a972782e4bdc38ff0b72ee69922e529ce'
ARCHIVE='vn_lunaria_windows_shell:exact-pe64-icon-groups'
CONFIG={'variant':'lunaria-exact-pe64-shell-icons-v1'}
MEMBERS=frozenset(f'ICON/{index}/1041' for index in range(1,9))


def selected(profile):
    profile_id=profile.get('profile_id')
    if profile_id==PROFILE[0] and profile.get('version')!=PROFILE[1]:
        raise PatchError('invalid_outputs')
    return (profile_id,profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras,registry):
    if not selected(profile):
        return False
    if registry is None or extras or plan.get('files')!=[{'name':NAME,'path':NAME,'size':SIZE,'sha256':PIN}]:
        raise PatchError('invalid_outputs')
    return True


def encode(registry,item,original,target,output,checkpoint=None,progress=None):
    if (item['name']!=NAME or item['path']!=NAME or item['original']!={'size':SIZE,'sha256':PIN}
            or item['output']['size']!=SIZE or item['payload']['algorithm']!=ALGORITHM):
        raise PatchError('invalid_outputs')
    for stream,code in ((original,'source_changed'),(target,'output_changed')):
        if stream.seek(0,2)!=SIZE:
            raise PatchError(code)
        stream.seek(0)
    _check(checkpoint)
    stock=original.read(SIZE)
    if sha256(stock).hexdigest()!=PIN:
        raise PatchError('source_changed')
    changed=target.read(SIZE)
    if sha256(changed).hexdigest()!=item['output']['sha256']:
        raise PatchError('output_changed')
    try:
        before=registry.inspect(ARCHIVE,original,CONFIG,version='1.0.0')
        after=registry.inspect(ARCHIVE,target,CONFIG,version='1.0.0')
        if before!=after or {member.name for member in before.members}!=MEMBERS:
            raise PatchError('output_changed')
        edits={}
        for member in before.members:
            _check(checkpoint)
            old,new=BytesIO(),BytesIO()
            registry.read_member(ARCHIVE,original,before,member.key,old,CONFIG,version='1.0.0')
            registry.read_member(ARCHIVE,target,after,member.key,new,CONFIG,version='1.0.0')
            if old.getbuffer()!=new.getbuffer():
                edits[member.key]=new
        canonical=BytesIO()
        registry.rebuild(ARCHIVE,original,before,edits,canonical,CONFIG,version='1.0.0')
        if not edits or canonical.getbuffer()!=changed:
            raise PatchError('output_changed')
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    copies=[]
    cursor=0
    # Exact difference runs in the admitted small carrier preserve shifted
    # writer's deterministic wire, including multiple changed bytes in a block.
    for offset in range(0,SIZE,BLOCK):
        _check(checkpoint)
        old,new=stock[offset:offset+BLOCK],changed[offset:offset+BLOCK]
        if old==new:
            continue
        for local,(byte,edited) in enumerate(zip(old,new,strict=True)):
            if byte==edited:
                continue
            at=offset+local
            if cursor<at:
                copies.append((cursor,cursor,at-cursor))
            cursor=at+1
    if cursor<SIZE:
        copies.append((cursor,cursor,SIZE-cursor))
    facts=delta_shifted_xor.encode(original,target,output,SIZE,SIZE,copies,checkpoint or (lambda:None))
    if progress:
        progress(SIZE)
    return facts
