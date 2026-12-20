# SPDX-License-Identifier: GPL-3.0-only
"""Emit a verified PDF append via the standard v2 installer bytecode."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC
from scriptneko.game_patches.errors import PatchError

MAX_APPENDIX = 16 * 1024**2
STOCK_SHA = '6f71892deb90122e0df0e45eb73fd1b814e26324c663f168fc7bbfeb48f9afb1'
STOCK_SIZE = 14_151_786
PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-optional-printable-devbook', '1.10.0')
DISPLAY_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-display-labels-and-printable-devbook', '1.11.0')
STILL_PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-lossless-jpeg-displays-and-devbook', '1.12.0')
NAME = 'DevelopmentBook.pdf'


def applies(profile, name, path):
    return (profile.get("profile_id"), profile.get("version")) in (PROFILE, DISPLAY_PROFILE, STILL_PROFILE) and name == path == NAME


def encode(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    if original_size != STOCK_SIZE or not original_size < output_size <= STOCK_SIZE + MAX_APPENDIX:
        raise PatchError('invalid_outputs')
    baseline, localized = sha256(), sha256()
    tail = STOCK_SIZE % BLOCK
    before_tail = STOCK_SIZE - (BLOCK + tail if tail else 0)
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as stream:
        stream.write(MAGIC + pack('<QQ', original_size, output_size))
        for offset in range(0, STOCK_SIZE, BLOCK):
            if checkpoint:
                checkpoint()
            count = STOCK_SIZE - offset if offset == before_tail else BLOCK
            prior = original.read(count)
            updated = target.read(count)
            if len(prior) != count:
                raise PatchError('source_changed')
            if prior != updated:
                raise PatchError('output_changed')
            baseline.update(prior)
            localized.update(updated)
            stream.write((b'C' if count == BLOCK else b'X') + pack('<QI', offset, count))
            if count != BLOCK:
                # Zero residual lets the existing reader copy the last partial stock block.
                stream.write(bytes(count))
            if progress:
                progress(offset + count)
            if offset + count == STOCK_SIZE:
                break
        if original.read(1) or baseline.hexdigest() != STOCK_SHA:
            raise PatchError('source_changed')
        for offset in range(STOCK_SIZE, output_size, CHUNK):
            if checkpoint:
                checkpoint()
            count = min(CHUNK, output_size - offset)
            appended = target.read(count)
            if len(appended) != count:
                raise PatchError('output_changed')
            localized.update(appended)
            stream.write(b'A' + pack('<I', count) + appended)
            if progress:
                progress(offset + count)
        if target.read(1):
            raise PatchError('output_changed')
        stream.write(b'E')
    return {'original_sha256': baseline.hexdigest(), 'output_sha256': localized.hexdigest()}
