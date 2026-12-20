# SPDX-License-Identifier: GPL-3.0-only
"""Zero-literal transport for verified append-only ARC20 rebuilds."""

from hashlib import sha256
from struct import unpack_from

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAX_BYTES
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


ARC_HEADER=b'BURIKO ARC20'
HEADER=16
WIRE=128
ADDRESS=96
MAX_ENTRIES=100_000


def directory(source,file_size):
    header=exact(source,0,HEADER)
    if header[:12]!=ARC_HEADER:
        raise PatchError('invalid_outputs')
    count,=unpack_from('<I',header,12)
    if not 0<count<=MAX_ENTRIES or HEADER+count*WIRE>file_size:
        raise PatchError('invalid_outputs')
    body=exact(source,HEADER,count*WIRE)
    start=HEADER+len(body)
    entries=[]
    for ordinal in range(count):
        row=body[ordinal*WIRE:(ordinal+1)*WIRE]
        offset,size=unpack_from('<II',row,ADDRESS)
        offset+=start
        if not start<=offset<=offset+size<=file_size:
            raise PatchError('invalid_outputs')
        entries.append((row,offset,size))
    return tuple(entries)


def verified_ranges(original,target,original_size,output_size,allowed_member,unchanged_prefix,checkpoint):
    """Bind a structural rebuild, leaving format semantics with the caller."""
    if not BLOCK<=original_size<output_size<=MAX_BYTES:
        raise PatchError('invalid_outputs')
    old=directory(original,original_size)
    new=directory(target,output_size)
    if len(old)!=len(new) or len(old)>original_size//WIRE:
        raise PatchError('invalid_outputs')
    destination=original_size
    position=0
    ranges=[]
    edited=[]
    for ordinal,((a,old_at,old_size),(b,new_at,new_size)) in enumerate(zip(old,new,strict=True)):
        checkpoint()
        if a==b:
            continue
        if (a[:ADDRESS]!=b[:ADDRESS] or a[ADDRESS+8:]!=b[ADDRESS+8:] or new_at!=destination
                or not old_size or not new_size or not allowed_member(ordinal,a[:ADDRESS])):
            raise PatchError('invalid_outputs')
        # Metadata edits are restricted to the two documented u32 fields.
        start=HEADER+ordinal*WIRE+ADDRESS
        ranges.append((position,position,start-position))
        position=start+8
        prefix=unchanged_prefix(original,target,ordinal,old_at,old_size,new_at,new_size)
        if type(prefix) is not int or not 0<=prefix<=min(old_size,new_size):
            raise PatchError('invalid_outputs')
        if prefix:
            if exact(original,old_at,prefix)!=exact(target,new_at,prefix):
                raise PatchError('output_changed')
            edited.append((old_at,new_at,prefix))
        destination+=new_size
    if not ranges or destination!=output_size:
        raise PatchError('invalid_outputs')
    ranges.append((position,position,original_size-position))
    return tuple(ranges+edited)


def write(original,target,output,*,original_size,output_size,stock_sha256,allowed_member,unchanged_prefix,
          checkpoint=lambda:None,progress=None):
    if original.seek(0,2)!=original_size or target.seek(0,2)!=output_size:
        raise PatchError('invalid_outputs')
    digest=sha256()
    for offset in range(0,original_size,CHUNK):
        checkpoint()
        digest.update(exact(original,offset,min(CHUNK,original_size-offset)))
    if digest.hexdigest()!=stock_sha256:
        raise PatchError('source_changed')
    ranges=verified_ranges(original,target,original_size,output_size,allowed_member,unchanged_prefix,checkpoint)
    proof=encode(original,target,output,original_size,output_size,ranges,checkpoint)
    if proof['original_sha256']!=stock_sha256 or proof['literal_bytes']:
        raise PatchError('source_changed')
    if progress:
        progress(output_size)
    return proof
