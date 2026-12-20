# SPDX-License-Identifier: GPL-3.0-only
"""Encode only the validated RGB and checksum changes in the exact unsigned Lucy PE."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack, unpack_from

from .delta import BLOCK, CHUNK, MAGIC, _check, _xor
from .errors import PatchError


PROFILE = ('profile_lucy_localization:windows-steam-430960-nkpack-en-shell-v2','2.1.0')
NAME = 'Lucy.exe'
SIZE = 1003008
PIN = '441183447a151cd1284b7d57909a4f043e9bc39692b5e7d43bb5f76041d0b30b'
CHECKSUM = 336
RGB = ((8340,32),(12604,32),(16868,48),(26508,64),(43444,96),(81500,128),(149124,256))


def requires_lucy_shell_delta(profile,name,path):
    if (profile.get('profile_id'),profile.get('version')) != PROFILE or NAME not in (name,path):
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def pe_checksum(data):
    total = 0
    for pos in range(0,SIZE,2):
        if not CHECKSUM <= pos < CHECKSUM+4:
            total += data[pos] | data[pos+1]<<8
            total = (total&0xffff)+(total>>16)
    total = (total&0xffff)+(total>>16)
    return (total&0xffff)+SIZE


def encode_lucy_shell_delta(original,target,output,original_size,output_size,checkpoint,progress):
    if (original_size,output_size)!=(SIZE,SIZE) or not BLOCK<=SIZE<=CHUNK:
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(SIZE+1)
    if len(stock)!=SIZE or sha256(stock).hexdigest()!=PIN:
        raise PatchError('source_changed')
    _check(checkpoint)
    changed = target.read(SIZE+1)
    if len(changed)!=SIZE or unpack_from('<I',changed,CHECKSUM)[0]!=pe_checksum(changed):
        raise PatchError('output_changed')
    comparison = bytearray(changed)
    comparison[CHECKSUM:CHECKSUM+4]=stock[CHECKSUM:CHECKSUM+4]
    for start,width in RGB:
        end=start+4*width*width
        for channel in range(3):
            comparison[start+channel:end:4]=stock[start+channel:end:4]
    if comparison!=stock:
        raise PatchError('output_changed')
    _check(checkpoint)
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',SIZE,SIZE))
        wire.write(b'X'+pack('<QI',0,SIZE))
        wire.write(_xor(stock,changed))
        wire.write(b'E')
    if progress:
        progress(SIZE)
    return {'original_sha256':PIN,'output_sha256':sha256(changed).hexdigest()}
