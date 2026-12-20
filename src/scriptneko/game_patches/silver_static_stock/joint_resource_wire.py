# SPDX-License-Identifier: GPL-3.0-only
"""Validate and encode canonical edits to the exact Silver Case resource pair."""

from io import BytesIO

from plugins.vn_silver_case_face_names.face_contact_archive import KEY
from plugins.vn_silver_case_face_names.face_contact_names import PATHS
from plugins.vn_unity_container.silver_case_ui_package import CrunchRecord
from plugins.vn_unity_container.texture_package import TextureRecord
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.oxenfree_sharedassets7_stock import encode
from scriptneko.game_patches.reader import require
from scriptneko.sdk import GameAssetError

from plugins.vn_silver_case_face_names.joint_face_resources import ASSET, SIDECAR, SilverCaseFaceResources


MAX_CHANGED_BYTES = 257 * 1024**2


class NativeComparison:
    """Check the regular codec's output against the export without making another copy."""

    def __init__(self,target,length,check):
        self.target,self.length,self.check = target,length,check
        self.position = 0

    def write(self,block):
        self.check()
        end = self.position+len(block)
        if end>self.length or exact(self.target,self.position,len(block))!=block:
            raise GameAssetError('output_changed','The native export differs from its canonical rebuild')
        self.position = end
        return len(block)

    def complete(self):
        require(self.position==self.length,'output_changed')


def files(index):
    return {name:{'size':size,'sha256':fingerprint.hex()} for name,size,fingerprint in index.state.files}


def attributes(state):
    if type(state) is TextureRecord and state.layout.stream_path:
        return state.pixel_offset,state.layout.byte_count
    if type(state) is CrunchRecord:
        return state.offset,state.size
    return None


def canonical_resource_outputs(sources,targets,config,stock,*,context,check,codec=None,face_key=KEY):
    codec = SilverCaseFaceResources() if codec is None else codec
    before,after = (codec.inspect(pair,config,context=context) for pair in (sources,targets))
    original,changed = files(before),files(after)
    require(original==stock,'source_changed')
    require(all(changed[n]['size']>=original[n]['size'] for n in stock)
            and sum(changed[n]['size']-original[n]['size'] for n in stock)<=MAX_CHANGED_BYTES,'output_changed')
    old_table,new_table = before.state.asset_index,after.state.asset_index
    old_start,new_start = old_table.state.data_offset,new_table.state.data_offset
    require(old_start==new_start and len(old_table.members)==len(new_table.members),'output_changed')
    roster = {m.key:m for m in before.members}
    require(roster.keys()=={m.key for m in after.members},'output_changed')
    spans = {name:[(0,0,original[name]['size'])] for name in stock}
    select = set()
    for left,right in zip(old_table.members,new_table.members,strict=True):
        check()
        require(left.key==right.key and left.name==right.name,'output_changed')
        old,new = left.state,right.state
        if old==new:
            continue
        key = face_key if old.path_id in PATHS else left.key
        require(key in roster and new_start+new.relative_offset>=original[ASSET]['size'],'output_changed')
        select.add(key)
        spans[ASSET].append((old_start+old.relative_offset,new_start+new.relative_offset,min(old.size,new.size)))
        if key==face_key:
            continue
        first,last = attributes(roster[key].state),attributes(after.member(key).state)
        require((first is None)==(last is None),'output_changed')
        if first is not None:
            require(last[0]>=original[SIDECAR]['size'],'output_changed')
            spans[SIDECAR].append((first[0],last[0],min(first[1],last[1])))
    require(select,'output_changed')
    require(sum(after.member(key).size for key in select)<=MAX_CHANGED_BYTES,'output_changed')
    replacements = {}
    for key in select:
        stream = BytesIO()
        codec.project(targets,after.member(key),stream)
        replacements[key] = stream
    comparison = {name:NativeComparison(targets[name],result['size'],check) for name,result in changed.items()}
    try:
        codec.rebuild(sources,before,replacements,comparison,config,context=context)
    except GameAssetError as error:
        if error.code=='output_changed':
            raise PatchError('output_changed') from error
        raise
    for output in comparison.values():
        output.complete()
    return changed,spans


def write(sources,targets,outputs,config,stock,*,context,checkpoint=lambda:None):
    changed,spans = canonical_resource_outputs(sources,targets,config,stock,context=context,check=checkpoint)
    require(outputs.keys()=={name for name in stock if stock[name]!=changed[name]},'invalid_outputs')
    return {name:encode(sources[name],targets[name],output,stock[name],changed[name],spans[name],checkpoint)
            for name,output in outputs.items()}
