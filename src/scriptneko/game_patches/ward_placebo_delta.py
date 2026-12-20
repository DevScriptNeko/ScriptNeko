# SPDX-License-Identifier: GPL-3.0-only
"""Emit a stock-dependent mask-only delta for the exact Ward Placebo recipe."""

from gzip import GzipFile
from hashlib import sha256
from struct import iter_unpack, pack

from .delta import BLOCK, CHUNK, MAGIC, _check
from .errors import PatchError


PROFILE = ('profile_the_25th_ward:windows-steam-scene-texture-v2-placebo', '2.3.0')
SOURCE = 'The25thWard_Data/Managed/Assembly-CSharp.dll'
SIZE = 3_072_512
STOCK = '52216a10aeb844edd5ce6c9bbd9392afab2a80c574d1840a81a3e63ecb6158c2'
SLICES = ((3_066_952,71),(3_068_376,70))


def requires_mask_delta(profile, name, path):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    if name==SOURCE or path==SOURCE:
        if name!=path:
            raise PatchError('invalid_outputs')
        return True
    return False


def checked_input(original, target, original_size, output_size, checkpoint):
    if (original_size,output_size)!=(SIZE,SIZE):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(SIZE+1)
    if len(stock)!=SIZE or sha256(stock).hexdigest()!=STOCK:
        raise PatchError('source_changed')
    _check(checkpoint)
    edited = target.read(SIZE+1)
    if len(edited)!=SIZE:
        raise PatchError('output_changed')
    cursor = 0
    for offset,height in SLICES:
        end = offset+20*height
        if stock[cursor:offset]!=edited[cursor:offset]:
            raise PatchError('output_changed')
        for (cell,) in iter_unpack('<I',edited[offset:end]):
            if cell not in (0,1):
                raise PatchError('output_changed')
        cursor = end
    if stock[cursor:]!=edited[cursor:]:
        raise PatchError('output_changed')
    return stock,edited


def encode_ward_mask_delta(original, target, output, original_size, output_size, checkpoint, progress):
    stock,edited = checked_input(original,target,original_size,output_size,checkpoint)
    prefix = min(SLICES[0][0]//BLOCK, SIZE//BLOCK-1)*BLOCK
    if not BLOCK<=SIZE-prefix<=CHUNK:
        raise PatchError('invalid_outputs')
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as stream:
        stream.write(MAGIC+pack('<QQ',SIZE,SIZE))
        for offset in range(0,prefix,BLOCK):
            _check(checkpoint)
            stream.write(b'C'+pack('<QI',offset,BLOCK))
            if progress:
                progress(offset+BLOCK)
        _check(checkpoint)
        stream.write(b'X'+pack('<QI',prefix,SIZE-prefix))
        stream.write(bytes(a^b for a,b in zip(stock[prefix:],edited[prefix:],strict=True)))
        stream.write(b'E')
    if progress:
        progress(SIZE)
    return {'original_sha256':STOCK,'output_sha256':sha256(edited).hexdigest()}
