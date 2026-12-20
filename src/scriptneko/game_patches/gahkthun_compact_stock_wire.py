# SPDX-License-Identifier: GPL-3.0-only
"""Verify native XFL placements and encode a stock-dependent C/X delta."""

from plugins.vn_liar_plain import xfl
from . import delta_shifted_xor, gahkthun_compact_stock_policy as policy
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.ward26_stock import prefix_and_suffix
from scriptneko.sdk import FormatError, GameAssetError


def present_change(codec, original, target, previous, current):
    if previous.size != current.size:
        return True
    return (codec.transfer(original, previous.state.position, previous.size)
            != codec.transfer(target, current.state.position, current.size))


def append_anchors(previous, current, stock, replacement):
    prefix, suffix = prefix_and_suffix(stock, replacement)
    anchors = []
    if prefix:
        anchors.append((previous.state.position, current.state.position, prefix))
    if suffix:
        anchors.append((previous.state.position + previous.size - suffix,
                        current.state.position + current.size - suffix, suffix))
    return anchors


def verify_changes(codec, original, target, old, new, scope, checkpoint):
    policy.require(len(old.members)==len(new.members) and len(old.state.metadata)==len(new.state.metadata))
    changed_regions, moved = [], []
    total = 0
    for previous, current in zip(old.members, new.members, strict=True):
        checkpoint()
        policy.require((previous.name,previous.key,previous.state.record)==(current.name,current.key,current.state.record))
        if not present_change(codec, original, target, previous, current):
            policy.require(previous.state.position==current.state.position)
            continue
        total += 1
        source = previous.state.position
        destination = current.state.position
        fit = current.size <= previous.size
        policy.require(destination==source if fit else destination>=old.state.length)
        before = xfl.read(original, source, previous.size)
        after = xfl.read(target, destination, current.size)
        policy.verify_edit(policy.selected_rule(scope, previous.name), before, after)
        if (source,previous.size)!=(destination,current.size):
            field = previous.state.record + 32
            changed_regions.append((field,field + 8))
        if fit:
            changed_regions.append((destination,destination + current.size))
        else:
            moved.append((destination,current.size,append_anchors(previous,current,before,after)))
    policy.require(total>0)
    copies = []
    cursor = 0
    for lower, upper in sorted(changed_regions):
        policy.require(cursor<=lower<upper<=old.state.length)
        if cursor<lower:
            copies.append((cursor,cursor,lower-cursor))
        cursor = upper
    if cursor<old.state.length:
        copies.append((cursor,cursor,old.state.length-cursor))
    for source, destination, count in copies:
        checkpoint()
        policy.require(codec.transfer(original,source,count)==codec.transfer(target,destination,count))
    expected_end = old.state.length
    for address,size,anchors in sorted(moved):
        policy.require(address==expected_end)
        expected_end += size
        copies.extend(anchors)
    policy.require(expected_end==new.state.length)
    return tuple(copies)


def write(scope, original, target, output, *, target_sha256, checkpoint=lambda:None):
    codec = xfl.LiarXfl()
    try:
        old,new = (codec.inspect(stream,xfl.CONFIG) for stream in (original,target))
        policy.require(old.state.length==scope['size'] and old.state.length<=new.state.length<=xfl.MAX_SOURCE)
        policy.require(codec.transfer(original,0,old.state.length).hex()==scope['sha256'],'source_changed')
        policy.require(codec.transfer(target,0,new.state.length).hex()==target_sha256,'output_changed')
        copies = verify_changes(codec,original,target,old,new,scope,checkpoint)
    except (FormatError,GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
    result = delta_shifted_xor.encode(original,target,output,old.state.length,new.state.length,copies,checkpoint)
    policy.require(result['original_sha256']==scope['sha256'],'source_changed')
    policy.require(result['output_sha256']==target_sha256 and result['literal_bytes']==0,'output_changed')
    return result
