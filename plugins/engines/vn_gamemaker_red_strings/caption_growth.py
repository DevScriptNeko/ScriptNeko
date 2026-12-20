# SPDX-License-Identifier: GPL-3.0-only
"""Private reviewed PushString operand retarget with minimal STRG-table growth.

No instructions are added or evaluated. One string-resource ID operand is
retargeted; an unchanged prototype string record is relocated with its sole
typed VARI.Name pointer. Review scopes are fixed by the provider, never taken
from user configuration.
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import struct
from ._native_txtr.growing_archive import GrowingArchive8, VARIANT, MAX_FILE
from ._native_txtr.strg_growth import strings, rebuild as change_strings
from ._native_txtr.prefix_wire import require


@dataclass(frozen=True)
class Scope:
    original_count: int
    control_id: int
    control_sha256: str
    prefix_size: int
    prefix_mask_sha256: str
    operand_offset: int
    variable_name_offset: int


def prefix_facts(raw, scope):
    value = bytearray(raw[:scope.prefix_size])
    for start in (4, scope.operand_offset, scope.variable_name_offset):
        require(0 <= start <= len(value)-4, 'scope', 'Reviewed caption field exceeds its metadata prefix')
        value[start:start+4] = bytes(4)
    return sha256(value).hexdigest()


def guard(raw, scope):
    require(type(raw) is bytes and type(scope) is Scope, 'scope', 'Expected immutable native caption bytes and reviewed scope')
    require(prefix_facts(raw, scope) == scope.prefix_mask_sha256, 'source', 'Native caption program or metadata differs from the reviewed edition')
    codec = GrowingArchive8(); index = codec.inspect(BytesIO(raw), {'variant': VARIANT}); records = strings(raw, index)
    vari = next((c for c in index.state.chunks if c[0]=='VARI'),None)
    require(vari is not None and scope.variable_name_offset==vari[2]+12
            and scope.variable_name_offset+20<=vari[3],
            'scope','The prototype reference is not the reviewed first typed VARI.Name field')
    require(index.state.chunks[-3][1] == scope.prefix_size and len(records) in (scope.original_count, scope.original_count+1),
            'source', 'Native STRG directory differs from the reviewed original/extended states')
    require(0 <= scope.control_id < scope.original_count and sha256(records[scope.control_id][1]).hexdigest() == scope.control_sha256,
            'control', 'Original shared control string must remain unchanged')
    require(struct.unpack_from('<I', raw, scope.operand_offset-4)[0] == 0xc0060000,
            'instruction', 'The approved caption operand is not an ordinary native PushString')
    operand, = struct.unpack_from('<I', raw, scope.operand_offset)
    require(operand == (scope.control_id if len(records)==scope.original_count else scope.original_count),
            'instruction', 'Only the approved original or appended caption string ID is admitted')
    pointer, value = records[0]
    require(value == b'prototype' and struct.unpack_from('<I', raw, scope.variable_name_offset)[0] == pointer+4,
            'identity', 'Native prototype and its typed VARI.Name identity must be preserved')
    require(struct.unpack_from('<4I', raw, scope.variable_name_offset+4) == (0xffffffff,0,0,0xffffffff),
            'identity', 'The reviewed prototype VARI entry has changed')
    require(sum(p == pointer for p, _ in records) == 1, 'identity', 'Native prototype record has an additional STRG alias')
    prefix = raw[:scope.prefix_size]
    def occurrences(value):
        needle=struct.pack('<I',value);positions=[];start=0
        while True:
            found=prefix.find(needle,start)
            if found<0:return positions
            positions.append(found);start=found+1
    require(occurrences(pointer) == [] and occurrences(pointer+4) == [scope.variable_name_offset],
            'identity', 'An unqualified prototype pointer reference remains in native metadata')
    strg = index.state.chunks[-3]
    if len(records)==scope.original_count:
        end = strg[2]+4+len(records)*4
        require(pointer == end and all(p >= end+4 for p, _ in records[1:]),
                'layout', 'The STRG extension cell would overlap an unreviewed record')
    else:
        require(pointer >= strg[2]+4+len(records)*4,
                'layout', 'Extended prototype must remain beyond the counted pointer table')
    return index, records, operand


def rebuild(raw, target, scope):
    """Retain old IDs/values, allocate one new caption ID only when needed."""
    index, records, operand = guard(raw, scope)
    require(type(target) is bytes and 0 < len(target) <= 1024**2 and b'\0' not in target,
            'literal', 'Expected one bounded native UTF-8 caption')
    try:target.decode('utf8','strict')
    except UnicodeError:require(False,'encoding','Caption is not strict UTF-8')
    if target == records[operand][1]:
        return raw
    if len(records)==scope.original_count+1:
        result = change_strings(raw, {operand:target}, selected_ids=(operand,))
        guard(result,scope)
        return result
    strg,txtr,audio=index.state.chunks[-3:]
    prefix=bytearray(raw[:txtr[1]]);appended=bytearray()
    prototype = struct.pack('<I',len(records[0][1]))+records[0][1]+b'\0'
    prototype_pointer=txtr[1];appended.extend(prototype)
    appended.extend(bytes((-(txtr[1]+len(appended)))%4))
    caption_pointer=txtr[1]+len(appended)
    appended.extend(struct.pack('<I',len(target))+target+b'\0')
    appended.extend(bytes((-len(appended))%128));delta=len(appended)
    require(len(raw)+delta<=MAX_FILE,'limit','Caption table growth exceeds512MiB')
    struct.pack_into('<I',prefix,strg[2],scope.original_count+1)
    struct.pack_into('<I',prefix,strg[2]+4,prototype_pointer)
    # This is the old prototype length cell. Its complete original record was
    # copied above, and its sole typed metadata pointer is redirected below.
    new_cell=strg[2]+4+scope.original_count*4
    require(new_cell==records[0][0],'layout','New STRG ID would overwrite unrelated bytes')
    struct.pack_into('<I',prefix,new_cell,caption_pointer)
    struct.pack_into('<I',prefix,scope.variable_name_offset,prototype_pointer+4)
    struct.pack_into('<I',prefix,scope.operand_offset,scope.original_count)
    struct.pack_into('<I',prefix,strg[1]+4,strg[3]-strg[2]+delta)
    struct.pack_into('<I',prefix,4,len(raw)+delta-8)
    textures=bytearray(raw[txtr[1]:audio[1]]);count,=struct.unpack_from('<I',textures,8)
    for ordinal in range(count):
        at=12+ordinal*4;descriptor,=struct.unpack_from('<I',textures,at)
        struct.pack_into('<I',textures,at,descriptor+delta)
        cell=descriptor-txtr[1]+4;pointer,=struct.unpack_from('<I',textures,cell)
        struct.pack_into('<I',textures,cell,pointer+delta)
    tail=bytearray(raw[audio[1]:]);audio_count,=struct.unpack_from('<I',tail,8)
    for ordinal in range(audio_count):
        at=12+ordinal*4;pointer,=struct.unpack_from('<I',tail,at);struct.pack_into('<I',tail,at,pointer+delta)
    result=bytes(prefix+appended+textures+tail)
    fresh,after,new_operand=guard(result,scope)
    require(new_operand==scope.original_count and tuple(v for _,v in after[:scope.original_count])==tuple(v for _,v in records)
            and after[-1][1]==target,'identity','Native table growth changed an old string identity/value')
    require(tuple((m.key,m.name,m.state.digest) for m in fresh.members)==tuple((m.key,m.name,m.state.digest) for m in index.members),
            'image','Native caption relocation changed an atlas')
    # Every pre-existing byte before TXTR remains exact outside these explicit
    # fixed fields; old string bodies 1..N are not relocated or rewritten.
    allowed=(4,strg[1]+4,strg[2],strg[2]+4,new_cell,scope.variable_name_offset,scope.operand_offset)
    compare=bytearray(result[:txtr[1]]);before=bytearray(raw[:txtr[1]])
    for at in allowed:compare[at:at+4]=before[at:at+4]=bytes(4)
    require(compare==before,'metadata','Caption growth changed unapproved native bytes')
    # Entire final AUDO, including gaps and payloads, differs only in its
    # counted absolute pointer cells. Metadata identity is separately guarded.
    old_audio=bytearray(raw[audio[1]:]);new_audio=bytearray(result[fresh.state.chunks[-1][1]:])
    for ordinal in range(audio_count):
        at=12+ordinal*4;old_audio[at:at+4]=new_audio[at:at+4]=bytes(4)
    require(old_audio==new_audio,'audio','Caption growth changed opaque audio bytes')
    return result
