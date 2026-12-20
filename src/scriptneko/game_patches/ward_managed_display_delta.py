# SPDX-License-Identifier: GPL-3.0-only
"""Encode verified Ward 2.4 data as existing stock-dependent v2 commands."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from .delta import BLOCK, CHUNK, MAGIC, _check, _xor
from .errors import PatchError
from .ward_placebo_delta import SIZE, SOURCE, STOCK


PROFILE = ('profile_the_25th_ward:windows-steam-scene-texture-v2-managed-display','2.4.0')


def requires_ward_managed_delta(profile, name, path):
    if (profile.get('profile_id'),profile.get('version')) != PROFILE:
        return False
    if name != SOURCE and path != SOURCE:
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def extent_parts(position, extent):
    while extent > CHUNK:
        size = min(CHUNK,extent-BLOCK)
        yield position,size
        extent -= size
        position += size
    if not BLOCK <= extent <= CHUNK:
        raise PatchError('invalid_outputs')
    yield position,extent


def encode_ward_managed_delta(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    from plugins.vn_unity_container.ward_managed_display import OLD_META, META_SIZE, OLD_US, MAX_FILE, inspect
    from scriptneko.sdk import GameAssetError

    if original_size != SIZE or not SIZE <= output_size <= MAX_FILE:
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(SIZE+1)
    if len(stock) != SIZE or sha256(stock).hexdigest() != STOCK:
        raise PatchError('source_changed')
    _check(checkpoint)
    revised = target.read(output_size+1)
    if len(revised) != output_size:
        raise PatchError('output_changed')
    try:
        inspect(revised)
    except GameAssetError as exc:
        raise PatchError('output_changed') from exc
    targets = [(0,SIZE)]
    if output_size > SIZE:
        targets.extend([(OLD_META,META_SIZE),(OLD_US,output_size-SIZE-META_SIZE)])

    offset = 0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as stream:
        stream.write(MAGIC+pack('<QQ',SIZE,len(revised)))
        for start,extent in targets:
            for position,size in extent_parts(start,extent):
                _check(checkpoint)
                if position+size > SIZE or offset+size > len(revised):
                    raise PatchError('invalid_outputs')
                # A source reference is enough at aligned unchanged blocks.
                # Any other extent is a bounded XOR against customer stock.
                before,after = stock[position:position+size],revised[offset:offset+size]
                if len(before) != len(after):
                    raise PatchError('invalid_outputs')
                if size == BLOCK and before == after:
                    stream.write(b'C'+pack('<QI',position,size))
                else:
                    stream.write(b'X'+pack('<QI',position,size))
                    stream.write(_xor(before,after))
                offset += size
                if progress:
                    progress(offset)
        if offset != len(revised):
            raise PatchError('invalid_outputs')
        stream.write(b'E')
    return {'original_sha256':STOCK,'output_sha256':sha256(revised).hexdigest()}
