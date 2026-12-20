# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative Windows icons for the exact unsigned Rose Guns Days 2 launcher."""
from hashlib import sha256
from io import BytesIO
from struct import unpack_from

from . import delta_shifted_xor
from .caffeine_shell_delta import checksum
from .delta import BLOCK, _check
from .errors import PatchError


PROFILE = ('profile_rose_guns_days_s2_shell:steam-4514210-windows-shell-icons', '1.0.0')
NAME = 'RoseGunsDays2.exe'
SIZE = 650240
STOCK = '5038372c9a5821b590ed6ba54e8c384135aa6ff4acee7de3b9a34a9bbcd2945c'
MASKED = '6df86a05e9d6491def2a37b4dc65ce30d143b7fc879bc3252f9db80e6a15af2c'
CHECKSUM = 352
RGB_PLANES = ((81112, 343256), (351488, 498944), (503592, 569128), (571216, 608080),
              (609272, 625656), (626208, 635424), (635848, 639944), (640112, 642416), (642552, 643576))


def selected(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, extras):
    if not selected(profile):
        return
    if extras or plan.get('files') != [{'name': NAME, 'path': NAME, 'size': SIZE, 'sha256': STOCK}]:
        raise PatchError('invalid_outputs')


def encode(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    if (original_size, output_size) != (SIZE, SIZE):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(SIZE+1)
    if len(stock) != SIZE or sha256(stock).hexdigest() != STOCK:
        raise PatchError('source_changed')
    _check(checkpoint)
    edited = target.read(SIZE+1)
    if len(edited) != SIZE or unpack_from('<I', edited, CHECKSUM)[0] != checksum(edited, CHECKSUM):
        raise PatchError('output_changed')
    masked = bytearray(edited)
    masked[CHECKSUM:CHECKSUM+4] = bytes(4)
    for start, end in RGB_PLANES:
        for channel in range(3):
            masked[start+channel:end:4] = bytes((end-start)//4)
    if sha256(masked).hexdigest() != MASKED:
        raise PatchError('output_changed')
    copies = [(offset, offset, min(SIZE-offset, BLOCK)) for offset in range(0, SIZE, BLOCK)
              if stock[offset:offset+BLOCK] == edited[offset:offset+BLOCK]]
    facts = delta_shifted_xor.encode(BytesIO(stock), BytesIO(edited), output, SIZE, SIZE, copies,
                                     checkpoint or (lambda: None))
    if progress:
        progress(SIZE)
    return facts
