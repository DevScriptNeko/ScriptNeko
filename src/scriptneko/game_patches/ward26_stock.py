# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent patch transport for the optional Ward title + name recipe."""

from hashlib import sha256

from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT
from scriptneko.game_patches.delta import _check
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.ward_managed_display_delta import encode_ward_managed_delta
from scriptneko.game_patches.ward_placebo_delta import SIZE, SOURCE, STOCK
from scriptneko.sdk import GameAssetError


PROFILE = ('profile_the_25th_ward:windows-steam-native-title-vector-and-face-labels','2.6.0')
ASSET = 'The25thWard_Data/resources.assets'
RESS = ASSET + '.resS'
PINS = {ASSET:(80_085_868,'3efff9e579d96d1cfe53b0ae99bf3f49dcf220ed7b903de8cd91cd7cca73424c'),
        RESS:(1_028_812_480,'99d6addf2df3cd51836bafb38829deed7a66f1a46e9986277a119585b860880c'),
        SOURCE:(SIZE,STOCK)}
FACE = frozenset((*range(4008,4025),4289,4290,4291,4430))
MESSAGES = frozenset((1069,1070,1074,1075,1077,1082,1086,1087,1088,1089,1090,1095,1097,1098,
                      1100,1101,1104,1105,1106,1107,1108,1110))
VISUAL = frozenset((1083,1091,1096,1103))
CONFIG = {'variant':VARIANT,'unity_version':'5.6.4p4'}
APPEND_LIMIT = 32 * 1024**2
RECORD_LIMIT = 16 * 1024**2


def require(condition,code='ward_26_stock_scope'):
    if not condition:
        raise PatchError(code)


def matches(profile):
    return (profile.get('profile_id'),profile.get('version')) == PROFILE


def validate_plan(profile,plan,outputs,extras):
    if not matches(profile):
        return
    require(not extras)
    declared = {row['name']:row for row in plan['files']}
    targets = {row['name']:row for row in outputs}
    require(declared.keys() == targets.keys() and len(declared)==len(plan['files'])==len(outputs))
    paired = {ASSET,RESS}
    require(not paired & declared.keys() or paired <= declared.keys())
    # Wider profile imports may include many untouched scene carriers.
    # They cannot smuggle an unqualified change through the generic delta.
    for name,row in declared.items():
        target = targets[name]
        require(row['path'] == name)
        before,after = (row['size'],row['sha256']),(target['size'],target['sha256'])
        if name in PINS:
            require(before == PINS[name])
        if before != after:
            require(name in (ASSET,SOURCE))


def prefix_and_suffix(before,after):
    """Reuse whole unchanged regions at both ends of an edited native record."""
    end = min(len(before),len(after))
    position = 0
    while position+1024 <= end and before[position:position+1024] == after[position:position+1024]:
        position += 1024
    start = position
    while start < end and before[start] == after[start]:
        start += 1
    tail = 0
    while tail+1024 <= end-start and before[len(before)-tail-1024:len(before)-tail] == after[len(after)-tail-1024:len(after)-tail]:
        tail += 1024
    while tail < end-start and before[-tail-1] == after[-tail-1]:
        tail += 1
    return start,tail


def asset_spans(original,target,output_size,checkpoint):
    codec = SerializedArchiveCodec()
    try:
        before,after = [codec.inspect(stream,CONFIG) for stream in (original,target)]
    except GameAssetError as error:
        raise PatchError('ward_26_stock_scope') from error
    stock,start = before.state.size,before.state.data_offset
    require(stock == PINS[ASSET][0] and stock < output_size <= stock+APPEND_LIMIT
            and after.state.size == output_size and after.state.data_offset == start)
    require(len(before.members) == len(after.members))
    expected = bytearray(before.state.prefix)
    expected[4:8] = after.state.prefix[4:8]
    edits = []
    for source,result in zip(before.members,after.members,strict=True):
        _check(checkpoint)
        left,right = source.state,result.state
        require(source.key == result.key and source.name == result.name and (left.ordinal,left.class_id,left.path_id,left.type_id,
                left.offset_field,left.size_field) == (right.ordinal,right.class_id,right.path_id,right.type_id,right.offset_field,right.size_field))
        if left == right:
            continue
        require((left.class_id == 114 and left.path_id in FACE) or (left.class_id == 49 and left.path_id in MESSAGES|VISUAL))
        native,placed = start+left.relative_offset,start+right.relative_offset
        require(0 < left.size <= RECORD_LIMIT and 0 < right.size <= RECORD_LIMIT and placed >= stock)
        for offset in (right.offset_field,right.size_field):
            expected[offset:offset+4] = after.state.prefix[offset:offset+4]
        edits.append((native,left.size,placed,right.size))
    require(expected == after.state.prefix and edits)
    spans = [(start,start,stock-start)]
    cursor = stock
    for source,length,output,count in edits:
        _check(checkpoint)
        padding = (-(cursor-start))%8
        require(output == cursor+padding and output+count <= output_size and (not padding or not any(exact(target,cursor,padding))))
        old,new = exact(original,source,length),exact(target,output,count)
        require(old != new)
        first,last = prefix_and_suffix(old,new)
        if first:
            spans.append((source,output,first))
        if last:
            spans.append((source+length-last,output+count-last,last))
        cursor = output+count
    require(cursor == output_size)
    return tuple(spans)


def write(original,target,sink,item,checkpoint=None,progress=None):
    name = item['name']
    require(name in (ASSET,SOURCE) and item['path'] == name)
    size,pin = PINS[name]
    require((item['original']['size'],item['original']['sha256']) == (size,pin))
    output = item['output']
    if name == ASSET:
        copies = asset_spans(original,target,output['size'],checkpoint)
        result = encode(original,target,sink,size,output['size'],copies,lambda:_check(checkpoint))
    else:
        result = encode_ward_managed_delta(original,target,sink,original_size=size,
                                           output_size=output['size'],checkpoint=checkpoint,progress=progress)
    require(result['original_sha256'] == pin and result['output_sha256'] == output['sha256'],'output_changed')
    if progress and name == ASSET:
        progress(output['size'])
    return result
