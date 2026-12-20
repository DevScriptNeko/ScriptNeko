# SPDX-License-Identifier: GPL-3.0-only
"""Derive copy spans without embedding original Root Double graphic archives."""
from plugins.vn_cri_iwaihime import cpk
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode
from scriptneko.sdk import GameAssetError
from plugins.vn_cri_root_double.background_itoc import body_for, native_index, views_for
from plugins.vn_cri_root_double import system_bank


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def merge(spans, old, new, size):
    if spans:
        left,right,length = spans[-1]
        if left+length==old and right+length==new:
            spans[-1] = left,right,length+size
            return
    spans.append((old,new,size))


def owned_directory(before, after):
    require(len(before.prefix)==len(after.prefix))
    prefix = bytearray(after.prefix)
    cells = [(before.stored_total,after.stored_total), (before.native_total,after.native_total),
             (before.aligned_total,after.aligned_total)]
    for first,later in zip(before.records,after.records,strict=True):
        cells.extend(((first.size_field,later.size_field),(first.native_field,later.native_field)))
    for stock,edited in cells:
        require((stock.position,stock.kind)==(edited.position,edited.kind))
        edited.patch(prefix,stock.value)
    require(prefix==before.prefix)


def native_edit(stock, target, first, later, kind, ordinal, checkpoint):
    if kind=='system':
        require(ordinal not in (system_bank.HCA_BANK,system_bank.CTAB_BANK))
        _,old = system_bank.native_bank(stock,first,ordinal)
        _,new = system_bank.native_bank(target,later,ordinal)
        views = tuple(system_bank.leaves(ordinal,old))
        other = tuple(system_bank.leaves(ordinal,new))
        require(views==other and all(view.mode>0 for view in views))
    else:
        require(first.native==later.native)
        old_type,old = body_for(stock,first,checkpoint)
        new_type,new = body_for(target,later,checkpoint)
        views = views_for(ordinal,old,kind)
        require(old_type==new_type and views==views_for(ordinal,new,kind))
    require(len(old)==len(new) and old!=new)
    cursor = 0
    for view in views:
        require(old[cursor:view.offset+32]==new[cursor:view.offset+32])
        cursor = view.offset+view.length
    require(old[cursor:]==new[cursor:])


def copy_plan(stock, target, kind, checkpoint):
    inspect = system_bank.outer_table if kind=='system' else native_index
    original, edited = inspect(stock), inspect(target)
    owned_directory(original,edited)
    matches = []
    if original.prefix==edited.prefix:
        merge(matches,0,0,len(original.prefix))
    touched = 0
    for ordinal,(first,later) in enumerate(zip(original.records,edited.records,strict=True)):
        checkpoint()
        last = ordinal==len(original.records)-1
        left = first.stored if last else cpk.aligned(first.stored)
        right = later.stored if last else cpk.aligned(later.stored)
        if left==right and (first.stored,first.native)==(later.stored,later.native) and cpk.read(stock,first.start,left)==cpk.read(target,later.start,right):
            merge(matches,first.start,later.start,left)
            continue
        native_edit(stock,target,first,later,kind,ordinal,checkpoint)
        original_padding = cpk.read(stock,first.start+first.stored,left-first.stored)
        target_padding = cpk.read(target,later.start+later.stored,right-later.stored)
        if len(original_padding)==len(target_padding):
            require(original_padding==target_padding)
        else:
            require(not any(original_padding) and not any(target_padding))
        touched += 1
    require(matches and touched)
    return original,edited,tuple(matches),touched


def write(stock, target, wire, kind, expected_original_sha256, expected_output_sha256, checkpoint=lambda:None):
    try:
        original,edited,copies,count = copy_plan(stock,target,kind,checkpoint)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    result = encode(stock,target,wire,original.source_size,edited.source_size,copies,checkpoint)
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes']) != (
            expected_original_sha256,expected_output_sha256,0):
        raise PatchError('output_changed')
    return dict(result, native_records_changed=count, unchanged_physical_spans=len(copies))
