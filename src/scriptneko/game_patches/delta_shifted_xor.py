# SPDX-License-Identifier: GPL-3.0-only
"""Use the existing block-delta runtime for aligned reads from shifted stock spans."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC, MAX_BYTES, _xor
from scriptneko.game_patches.errors import PatchError


def exact(stream, offset, count):
    stream.seek(offset)
    data = stream.read(count)
    if len(data) != count:
        raise PatchError('source_changed')
    return data


def encode(original, target, output, original_size, output_size, copies, checkpoint=lambda: None, *, shifted=()):
    if not (BLOCK <= original_size <= MAX_BYTES and BLOCK <= output_size <= MAX_BYTES):
        raise PatchError('invalid_outputs')
    if not copies or len(copies) > output_size//4:
        raise PatchError('invalid_outputs')
    after = 0
    for source, destination, count in copies:
        if not (0 < count and 0 <= source <= original_size-count and after <= destination <= output_size-count):
            raise PatchError('invalid_outputs')
        after = destination+count
    # Optional appended regions can use the native member's stock position
    # directly. Keep each block on one mapping. A short gap (e.g. alignment
    # padding) joins the preceding residual because X commands require at
    # least one block. The ordinary copy bounds stay independently checked.
    spans = []
    end = 0
    for i, (source, destination, count) in enumerate(shifted):
        limit = shifted[i+1][1] if i+1 < len(shifted) else output_size
        tail = limit - destination - count
        if not (count >= BLOCK and 0 <= tail and limit <= output_size
                and max(after, BLOCK, end) <= destination and (destination == end or destination-end >= BLOCK)):
            raise PatchError('invalid_outputs')
        end = limit if tail < BLOCK else destination + count
        if not 0 <= source <= original_size-(end-destination):
            raise PatchError('invalid_outputs')
        spans.append((source, destination, end))
    span = 0
    for handle, size, code in ((original,original_size,'source_changed'),(target,output_size,'output_changed')):
        if handle.seek(0,2)!=size:
            raise PatchError(code)
    stock_hash, target_hash = sha256(),sha256()
    for offset in range(0,original_size,CHUNK):
        checkpoint()
        stock_hash.update(exact(original,offset,min(CHUNK,original_size-offset)))
    target.seek(0)

    index = position = copy_bytes = xor_bytes = 0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',original_size,output_size))
        while position < output_size:
            checkpoint()
            anchor = None
            limit = output_size
            if span < len(spans):
                start, dest, stop = spans[span]
                if position < dest:
                    limit = dest
                else:
                    limit = stop
                    anchor = start + position - dest
            width = BLOCK if limit-position >= 2*BLOCK else limit-position
            end = position+width
            after = target.read(width)
            if len(after)!=width:
                raise PatchError('output_changed')
            target_hash.update(after)
            if anchor is not None:
                before = exact(original, anchor, width)
                if width == BLOCK and before == after:
                    wire.write(b'C'+pack('<QI',anchor,width))
                    copy_bytes += width
                else:
                    wire.write(b'X'+pack('<QI',anchor,width))
                    wire.write(_xor(before,after))
                    xor_bytes += width
                position = end
                if end == stop:
                    span += 1
                continue
            if width == BLOCK and index < len(copies):
                source, destination, count = copies[index]
                if destination <= position and end <= destination+count:
                    offset = source+position-destination
                    if exact(original,offset,width)!=after:
                        raise PatchError('output_changed')
                    wire.write(b'C'+pack('<QI',offset,width))
                    copy_bytes += width
                    position = end
                    if end==destination+count:
                        index += 1
                    continue
            anchor, best = min(position,original_size-width),0
            while index < len(copies):
                source, destination, count = copies[index]
                if destination>=end:
                    break
                first, stop = max(position,destination),min(end,destination+count)
                if exact(original,source+first-destination,stop-first)!=after[first-position:stop-position]:
                    raise PatchError('output_changed')
                aligned = source+position-destination
                if stop-first>best and 0 <= aligned <= original_size-width:
                    anchor,best = aligned,stop-first
                if stop < destination+count:
                    break
                index += 1
            before = exact(original,anchor,width)
            wire.write(b'X'+pack('<QI',anchor,width))
            wire.write(_xor(before,after))
            xor_bytes += width
            position = end
        if target.read(1) or index!=len(copies) or span!=len(spans):
            raise PatchError('output_changed')
        wire.write(b'E')
    return dict(original_sha256=stock_hash.hexdigest(),output_sha256=target_hash.hexdigest(),
                stock_copy_bytes=copy_bytes,stock_xor_bytes=xor_bytes,literal_bytes=0)
