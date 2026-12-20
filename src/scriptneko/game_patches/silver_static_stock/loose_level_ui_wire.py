# SPDX-License-Identifier: GPL-3.0-only
"""Validate exact native UI-only Silver Case level edits before encoding stock deltas."""

from io import BytesIO

from plugins.vn_unity_container.silver_case_ui_package import MAX_OBJECT,SilverCaseUiArchive
from scriptneko.game_patches import midblock_window,short_resize_stock_delta
from scriptneko.game_patches.delta import ALGORITHM,BLOCK
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced
from scriptneko.game_patches.oxenfree_sharedassets7_stock import encode
from scriptneko.game_patches.reader import hash_stream,require
from scriptneko.sdk import GameAssetError

from .joint_resource_wire import NativeComparison


def arithmetic(before,after):
    old,new = before['size'],after['size']
    if short_resize_stock_delta.valid_sizes(old,new):
        return short_resize_stock_delta.ALGORITHM
    if midblock_window.valid_sizes(old,new):
        return midblock_window.ALGORITHM
    return ALGORITHM


def canonical(original,target,before,after,config,stock_rows,checkpoint):
    codec = SilverCaseUiArchive()
    original.seek(0)
    require(hash_stream(original,before['size'],checkpoint)==before,'source_changed')
    limit = before['size'] + len(stock_rows)*(MAX_OBJECT+7)
    require(before['size']<after['size']<=limit,'output_changed')
    target.seek(0)
    require(hash_stream(target,limit,checkpoint)==after,'output_changed')
    stock,revised = (codec.inspect(value,config) for value in (original,target))
    start = stock.state.data_offset
    require(revised.state.data_offset==start and len(stock.members)==len(revised.members)==len(stock_rows),'output_changed')
    changes,extents = {},[(0,0,before['size'])]
    for left,right in zip(stock.members,revised.members,strict=True):
        one,two = left.state,right.state
        require(left.key==right.key and left.name==right.name,'output_changed')
        require(stock_rows[str(one.path_id)]==[one.relative_offset,one.size],'source_changed')
        if one==two:
            continue
        require(start+two.relative_offset>=before['size'],'output_changed')
        raw = codec.read(target,start+two.relative_offset,two.size)
        changes[left.key] = BytesIO(raw)
        extents.append((start+one.relative_offset,start+two.relative_offset,min(one.size,two.size)))
    require(changes,'output_changed')
    checked = NativeComparison(target,after['size'],checkpoint)
    try:
        codec.rebuild(original,stock,changes,checked,config)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    checked.complete()
    return extents


def write(original,target,destination,before,after,config,stock_rows,checkpoint=lambda:None):
    anchors = canonical(original,target,before,after,config,stock_rows,checkpoint)
    old,new = before['size'],after['size']
    dialect = arithmetic(before,after)
    if dialect!=ALGORITHM:
        codec = short_resize_stock_delta if dialect==short_resize_stock_delta.ALGORITHM else midblock_window
        wire = codec.encode(exact(original,0,old),exact(target,0,new))
        require(destination.write(wire) in (None,len(wire)),'output_changed')
        return {'original_sha256':before['sha256'],'output_sha256':after['sha256'],
                'literal_bytes':0,'stock_copy_bytes':0,'stock_xor_bytes':new}
    tail = new if new<2*BLOCK else BLOCK+new%BLOCK
    if tail>old:
        result = balanced(original,target,destination,old,new,checkpoint)
        require((result['original_sha256'],result['output_sha256'])==(before['sha256'],after['sha256']),'output_changed')
        return result
    return encode(original,target,destination,before,after,anchors,checkpoint)
