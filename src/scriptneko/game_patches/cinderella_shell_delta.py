# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent Windows launcher payload for the exact Cinderella shell profile."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.game_assets.profile_ids import canonical_profile_id
from .delta import BLOCK, CHUNK, MAGIC, _check, _xor
from .errors import PatchError


PROFILE = ('profile_cinderella_localization:steam-windows-opening-and-launcher-icons','1.10.0')
SIZES = (16,32,48,64,128,256)
CARRIERS = {
    'CinderellaPhenomenon.exe': (386048,
        'c02fd93f6a9ad7127d030c77d1528aaca120163b44d6e9fbabcc81222019b2dc',
        '07f59f524ab6d69c5fa52c62ec9c399d172662ea88dd9d8b8a92b57845caaa9b',
        (13712,14840,19104,28744,45680,113304)),
    'lib/windows-i686/CinderellaPhenomenon.exe': (387584,
        '79de0356c2d4ec9305bd76b036297918bf1da9de60b8851341992e264c3f9d6c',
        '38a70639bcebe13604f12c6aae06a638511cb6c34c9106ba154cb9b847941aa9',
        (15320,16448,20712,30352,47288,114912)),
}


def requires_cinderella_shell_delta(profile, name, path):
    if (canonical_profile_id(profile.get('profile_id')),profile.get('version')) != PROFILE:
        return False
    if name not in CARRIERS and path not in CARRIERS:
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def encode_cinderella_shell_delta(original, target, output, *, name, original_size, output_size,
                                  checkpoint=None, progress=None):
    size,stock_pin,masked_pin,offsets = CARRIERS[name]
    if (original_size,output_size) != (size,size) or not BLOCK <= size <= CHUNK:
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(size+1)
    if len(stock) != size or sha256(stock).hexdigest() != stock_pin:
        raise PatchError('source_changed')
    _check(checkpoint)
    edited = target.read(size+1)
    if len(edited) != size:
        raise PatchError('output_changed')
    masked = bytearray(edited)
    for width,start in zip(SIZES,offsets,strict=True):
        pixels = start+40
        for channel in range(3):
            masked[pixels+channel:pixels+4*width*width:4] = bytes(width*width)
    if sha256(masked).hexdigest() != masked_pin:
        raise PatchError('output_changed')

    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as zipped:
        zipped.write(MAGIC+pack('<QQ',size,size))
        zipped.write(b'X'+pack('<QI',0,size))
        zipped.write(_xor(stock,edited))
        zipped.write(b'E')
    if progress:
        progress(size)
    return {'original_sha256':stock_pin,'output_sha256':sha256(edited).hexdigest()}
