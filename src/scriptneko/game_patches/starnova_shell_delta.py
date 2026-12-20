# SPDX-License-Identifier: GPL-3.0-only
"""Encode stock-only changes to the exact Starnova Windows launcher icon planes."""

from gzip import GzipFile
from hashlib import sha256
from struct import iter_unpack, pack, unpack_from

from scriptneko.game_assets.profile_ids import canonical_profile_id
from .delta import BLOCK, MAGIC, _check, _xor
from .errors import PatchError


PROFILE = ('profile_shining_song_starnova_graphics:steam-windows-exact-shell-icons-v10', '1.10.0')
DISPLAY_PROFILE = ('profile_shining_song_starnova_graphics:steam-windows-exact-engine-access-ui-v11', '1.11.0')
CHECKSUM = 216
CARRIERS = {
    'ShiningSongStarnova.exe': (
        386048,
        'd166d7c5feeda271ac6faa79d862b744dbf872a24db3a6a8348be3741721136d',
        '74708127cb504daf5e782f0680586006ffbef019e5c239d5951c5e2aa5955fd5',
        ((13752,275896),(284128,349664),(351752,368136),(368688,377904),(378328,382424),(382592,383616)),
    ),
    'lib/windows-i686/ShiningSongStarnova.exe': (
        387584,
        '07b8398a44f7d99f1d32b0eeabdbcaf31b582dc4634199de845140dec474defc',
        'c3319a99cd2f3a1f6cb9baead96d4a6d087723f02590a1aa4618a43bd04514de',
        ((15360,277504),(285736,351272),(353360,369744),(370296,379512),(379936,384032),(384200,385224)),
    ),
}
BY_SIZE = {record[0]:record for record in CARRIERS.values()}


def applies(profile,name,path):
    if (canonical_profile_id(profile.get('profile_id')),profile.get('version')) not in (PROFILE,DISPLAY_PROFILE) or (name not in CARRIERS and path not in CARRIERS):
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def checksum(raw):
    total=sum(word for word, in iter_unpack('<H',raw[:CHECKSUM]+raw[CHECKSUM+4:]))
    while total >> 16:
        total=(total & 0xffff)+(total >> 16)
    return total+len(raw)


def masked_hash(raw,slots):
    masked=bytearray(raw)
    masked[CHECKSUM:CHECKSUM+4]=bytes(4)
    for start,end in slots:
        for channel in range(3):
            masked[start+channel:end:4]=bytes((end-start)//4)
    return sha256(masked).hexdigest()


def encode(original,target,output,*,original_size,output_size,checkpoint=None,progress=None):
    if original_size not in BY_SIZE or original_size != output_size or original_size < BLOCK:
        raise PatchError('invalid_outputs')
    size,stock_pin,stable,slots=BY_SIZE[original_size]
    _check(checkpoint)
    stock=original.read(size+1)
    if len(stock)!=size or sha256(stock).hexdigest()!=stock_pin:
        raise PatchError('source_changed')
    _check(checkpoint)
    changed=target.read(size+1)
    if (len(changed)!=size or masked_hash(changed,slots)!=stable
            or checksum(changed)!=unpack_from('<I',changed,CHECKSUM)[0]):
        raise PatchError('output_changed')
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0) as wire:
        wire.write(MAGIC+pack('<QQ',size,size))
        wire.write(b'X'+pack('<QI',0,size))
        wire.write(_xor(stock,changed))
        wire.write(b'E')
    if progress:
        progress(size)
    return {'original_sha256':stock_pin,'output_sha256':sha256(changed).hexdigest()}
