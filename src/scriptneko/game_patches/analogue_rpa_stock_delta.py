# SPDX-License-Identifier: GPL-3.0-only
"""Transport the verified Analogue append-only RPA without raw literal commands."""

from gzip import GzipFile
from hashlib import sha256
import re
from struct import pack

from scriptneko.game_patches.delta import BLOCK, MAGIC, MAX_BYTES, _check, _xor
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_analogue_localization:steam-windows-exact-en-terminal-five-queue-labels-v11','3.10.0')
OUTFIT_PROFILE = ('profile_analogue_localization:steam-windows-exact-en-terminal-outfit-output-v12', '3.11.0')
NATIVE_JPEG_PROFILE = ('profile_analogue_localization:steam-windows-exact-en-terminal-outfit-and-native-jpegs-v13', '3.12.0')
SOURCE = 'game/data.rpa'
STOCK = {'size':56592058,'sha256':'886e131c5412b34e5628de33a4d0e185d4de47fdbfe8a9c9860e760c28535bdd'}
HEADER = re.compile(rb'RPA-3\.0 ([0-9a-f]{16}) ([0-9a-f]{8})\n')


def matches(profile,name,path):
    return (profile.get('profile_id'),profile.get('version')) in (PROFILE,OUTFIT_PROFILE,NATIVE_JPEG_PROFILE) and name==path==SOURCE


def complete(stream,size,error):
    data = stream.read(size)
    if len(data)!=size:
        raise PatchError(error)
    return data


def validate_header(stock,target,original_size,target_size):
    old = HEADER.fullmatch(stock[:34])
    new = HEADER.fullmatch(target[:34])
    if not old or not new or old[2]!=new[2] or not 34<=int(old[1],16)<original_size<=int(new[1],16)<target_size:
        raise PatchError('output_changed')
    if stock[34:]!=target[34:]:
        raise PatchError('output_changed')


def write(original,target,output,original_info,target_info,checkpoint=None,progress=None):
    original_size,target_size = original_info['size'],target_info['size']
    if original_info!=STOCK or not original_size<target_size<=MAX_BYTES:
        raise PatchError('invalid_outputs')
    baseline,revised = sha256(),sha256()
    position,copied,xor = 0,0,0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',original_size,target_size))
        while position<target_size:
            _check(checkpoint)
            remaining = target_size-position
            width = BLOCK if remaining>=2*BLOCK else remaining
            edited = complete(target,width,'output_changed')
            revised.update(edited)
            stock_width = max(0,min(width,original_size-position))
            prior = b''
            if stock_width:
                original.seek(position)
                prior = complete(original,stock_width,'source_changed')
                baseline.update(prior)
                comparable = edited[:stock_width]
                if position==0:
                    validate_header(prior,comparable,original_size,target_size)
                elif prior!=comparable:
                    raise PatchError('output_changed')
            if width==BLOCK and prior==edited:
                wire.write(b'C'+pack('<QI',position,width))
                copied += width
            else:
                # Fit each residual to locally available stock, including the short RPA append.
                anchor = min(position,original_size-width)
                original.seek(anchor)
                donor = complete(original,width,'source_changed')
                wire.write(b'X'+pack('<QI',anchor,width)+_xor(donor,edited))
                xor += width
            position += width
            if progress:
                progress(position)
        original.seek(original_size)
        if original.read(1) or baseline.hexdigest()!=STOCK['sha256']:
            raise PatchError('source_changed')
        if target.read(1) or revised.hexdigest()!=target_info['sha256']:
            raise PatchError('output_changed')
        wire.write(b'E')
    return dict(original_sha256=baseline.hexdigest(),output_sha256=revised.hexdigest(),
                stock_copy_bytes=copied,stock_xor_bytes=xor,literal_bytes=0)
