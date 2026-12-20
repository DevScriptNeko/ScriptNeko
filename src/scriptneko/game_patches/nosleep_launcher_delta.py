# SPDX-License-Identifier: GPL-3.0-only
"""Use the installed stock as the only source for native No Sleep launcher patches."""
from gzip import GzipFile
from hashlib import sha256
from struct import iter_unpack, pack, unpack_from

from .delta import BLOCK, CHUNK, MAGIC, _check, _xor
from .errors import PatchError
from .nosleep_launcher_layouts import CARRIERS, DISPLAY_LAUNCHER


PROFILE=('profile_nosleep_native_assets:en-native-linked-launcher-v4', '1.4.0')
DISPLAY_PROFILE=('profile_nosleep_native_assets:en-native-linked-launcher-display-v5', '1.5.0')


def applies(profile,name,path):
    if (profile.get('profile_id'),profile.get('version')) not in (PROFILE,DISPLAY_PROFILE) or (name not in CARRIERS and path not in CARRIERS):
        return False
    if name!=path:
        raise PatchError('invalid_outputs')
    return True


def masked(body,spec):
    result=bytearray(body)
    at=spec['checksum']
    result[at:at+4]=bytes(4)
    for _,at,size,kind,width in spec['members']:
        if kind=='icon':
            for channel in range(3):
                result[at+40+channel:at+40+width*width*4:4]=bytes(width*width)
        else:
            result[at:at+size]=bytes(size)
    return sha256(result).hexdigest()


def checksum(raw,offset):
    total=0
    for (word,) in iter_unpack('<H',raw[:offset]+raw[offset+4:]):
        total+=word
        total=(total&65535)+(total>>16)
    return ((total&65535)+(total>>16)+len(raw))&0xffffffff


def encode(original,target,output,*,name,original_size,output_size,checkpoint=None,progress=None,display=False):
    spec=DISPLAY_LAUNCHER if display and name=='Launcher.exe' else CARRIERS[name]
    size=spec['size']
    if (original_size,output_size)!=(size,size):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock=original.read(size+1)
    if len(stock)!=size or sha256(stock).hexdigest()!=spec['sha256']:
        raise PatchError('source_changed')
    _check(checkpoint)
    edited=target.read(size+1)
    offset=spec['checksum']
    if len(edited)!=size or masked(edited,spec)!=spec['masked'] or unpack_from('<I',edited,offset)[0]!=checksum(edited,offset):
        raise PatchError('output_changed')
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0) as zipped:
        zipped.write(MAGIC+pack('<QQ',size,size))
        for position in range(0,size,CHUNK):
            _check(checkpoint)
            stop=min(size,position+CHUNK)
            if stop-position<BLOCK:
                raise PatchError('invalid_outputs')
            zipped.write(b'X'+pack('<QI',position,stop-position))
            zipped.write(_xor(stock[position:stop],edited[position:stop]))
            if progress:
                progress(stop)
        zipped.write(b'E')
    return {'original_sha256':spec['sha256'],'output_sha256':sha256(edited).hexdigest()}
