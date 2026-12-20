# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only Windows shell icon updates for the exact Seven Days executable."""

from gzip import GzipFile
from hashlib import sha256
from struct import iter_unpack,pack,unpack_from

from .delta import BLOCK,CHUNK,MAGIC,_check,_xor
from .errors import PatchError
from . import caffeine_shell_delta, starnova_shell_delta


PROFILE=('profile_seven_days_en:local-exact-english-with-windows-shell-icon','1.7.9')
NAME='Seven Days.eXe'
SIZE=3469824
STOCK='4f43942b559b08fffe72b1e24e486f5329e656c055def8362529243f75341164'
MASKED='5357b82956c5fd1e7b6952058a95086c8f1129a1f54354867664dc770eea64ad'
PIXELS=3368572+40
CHECKSUM=600


def applies(profile,name,path):
    if caffeine_shell_delta.applies(profile, name, path):
        return True
    if starnova_shell_delta.applies(profile,name,path):
        return True
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE or NAME not in (name,path):
        return False
    if name!=path:
        raise PatchError('invalid_outputs')
    return True


def checksum(raw):
    value=0
    for (word,) in iter_unpack('<I',raw[:CHECKSUM]+raw[CHECKSUM+4:]):
        value=(value&0xffffffff)+(value>>32)+word
    value=(value&0xffffffff)+(value>>32)
    value=(value&0xffff)+(value>>16)
    return ((value&0xffff)+(value>>16))%65536+len(raw)


def encode(original,target,output,*,original_size,output_size,checkpoint=None,progress=None):
    if original_size in caffeine_shell_delta.BY_SIZE:
        return caffeine_shell_delta.encode(original, target, output, original_size=original_size,
            output_size=output_size, checkpoint=checkpoint, progress=progress)
    if original_size in starnova_shell_delta.BY_SIZE:
        return starnova_shell_delta.encode(original,target,output,original_size=original_size,
            output_size=output_size,checkpoint=checkpoint,progress=progress)
    if (original_size,output_size)!=(SIZE,SIZE):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock=original.read(SIZE+1)
    if len(stock)!=SIZE or sha256(stock).hexdigest()!=STOCK:
        raise PatchError('source_changed')
    _check(checkpoint)
    edited=target.read(SIZE+1)
    if len(edited)!=SIZE:
        raise PatchError('output_changed')
    masked=bytearray(edited)
    masked[CHECKSUM:CHECKSUM+4]=bytes(4)
    for channel in range(3):
        masked[PIXELS+channel:PIXELS+64*64*4:4]=bytes(64*64)
    if sha256(masked).hexdigest()!=MASKED or unpack_from('<I',edited,CHECKSUM)[0]!=checksum(edited):
        raise PatchError('output_changed')
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0) as zipped:
        zipped.write(MAGIC+pack('<QQ',SIZE,SIZE))
        for offset in range(0,SIZE,CHUNK):
            stop=min(offset+CHUNK,SIZE)
            assert stop-offset>=BLOCK
            _check(checkpoint)
            zipped.write(b'X'+pack('<QI',offset,stop-offset))
            zipped.write(_xor(stock[offset:stop],edited[offset:stop]))
            if progress:
                progress(stop)
        zipped.write(b'E')
    return {'original_sha256':STOCK,'output_sha256':sha256(edited).hexdigest()}
