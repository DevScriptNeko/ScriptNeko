# SPDX-License-Identifier: GPL-3.0-only
"""Strict C/X-only issuer for the exact Answer Arcs launcher icon recipe."""

from hashlib import sha256

from plugins.vn_umineko_answer_arcs_windows_shell.plugin import FILENAME,MUTABLE,SIZE,STOCK,validate_executable
from scriptneko.sdk import GameAssetError
from .delta_shifted_xor import encode,exact
from .errors import PatchError
from .reader import require

PROFILE = ('profile_umineko_answer_arcs_shell:windows-steam-639490-four-launcher-icons','1.0.0')


def applies(profile):
    return (profile.get('profile_id'), profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if applies(profile):
        require(not extras and tuple(profile['source_locales'])==('en',),'invalid_outputs')
        require(plan['files']==[dict(name=FILENAME,path=FILENAME,size=SIZE,sha256=STOCK)],'source_changed')


def write(profile,item,original,target,output,checkpoint=None,progress=None):
    check=checkpoint or (lambda:None)
    require(applies(profile) and item['name']==item['path']==FILENAME and item['output']['size']==SIZE,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':STOCK},'source_changed')
    before,after=exact(original,0,SIZE),exact(target,0,SIZE)
    require(sha256(before).hexdigest()==STOCK,'source_changed')
    require(sha256(after).hexdigest()==item['output']['sha256'] and after!=before,'output_changed')
    try:
        validate_executable(after)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    spans=[]
    position=0
    for start,end in MUTABLE:
        check()
        require(position<=start and before[position:start]==after[position:start],'output_changed')
        if position<start:
            spans.append((position,position,start-position))
        position=end
    require(before[position:]==after[position:],'output_changed')
    spans.append((position,position,SIZE-position))
    result=encode(original,target,output,SIZE,SIZE,spans,check)
    require(not result['literal_bytes'] and result['original_sha256']==STOCK
            and result['output_sha256']==item['output']['sha256'],'output_changed')
    if progress:
        progress(SIZE)
    return result
