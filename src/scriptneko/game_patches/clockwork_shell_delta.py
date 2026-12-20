# SPDX-License-Identifier: GPL-3.0-only
"""Author a stock-relative patch for the exact unsigned Clockwork launcher."""

from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
from struct import pack

from scriptneko.sdk import GameAssetError

from .delta import BLOCK, MAGIC, _check, _xor
from .errors import PatchError


PROFILE = ('profile_clockwork_ley_line_shell:windows-steam-exact-unsigned-shell-v1', '1.0.0')
FILE = 'leylinelauncher.exe'


def applies(profile, name, path):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    if name != FILE or path != FILE:
        raise PatchError('invalid_outputs')
    return True


def encode(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    from plugins.vn_nknoevl_extra import clockwork_shell as shell

    if (original_size, output_size) != (shell.SIZE, shell.SIZE):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(shell.SIZE + 1)
    if len(stock) != shell.SIZE or sha256(stock).hexdigest() != shell.STOCK:
        raise PatchError('source_changed')
    edited = target.read(shell.SIZE + 1)
    if len(edited) != shell.SIZE:
        raise PatchError('output_changed')
    archive = shell.ClockworkShellArchive()
    config = {'variant': shell.VARIANT}
    before = BytesIO(stock)
    canonical = BytesIO()
    try:
        archive.rebuild(before, archive.inspect(before, config), {
            f'item-{index}': BytesIO(edited[start:start+size])
            for index, (_, start, size) in enumerate(shell.TABLE)
        }, canonical, config)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    if canonical.getvalue() != edited:
        raise PatchError('output_changed')

    with GzipFile(fileobj=output, mode='wb', mtime=0, filename='', compresslevel=6) as wire:
        wire.write(MAGIC + pack('<QQ', original_size, output_size))
        for position in range(0, output_size, BLOCK):
            _check(checkpoint)
            end = min(position + BLOCK, output_size)
            if output_size - end < BLOCK:
                end = output_size
            prior, after = stock[position:end], edited[position:end]
            if len(prior) == BLOCK and prior == after:
                wire.write(b'C' + pack('<QI', position, BLOCK))
            else:
                wire.write(b'X' + pack('<QI', position, len(prior)))
                wire.write(_xor(prior, after))
            if progress:
                progress(end)
            if end == output_size:
                break
        wire.write(b'E')
    return {'original_sha256': shell.STOCK, 'output_sha256': sha256(edited).hexdigest()}
