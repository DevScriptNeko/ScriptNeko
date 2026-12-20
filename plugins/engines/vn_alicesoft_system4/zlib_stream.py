# SPDX-License-Identifier: GPL-3.0-only
"""Bounded zlib streams used by plain System 4 resources."""
import zlib

from scriptneko.sdk import GameAssetError


def expand(data, size, limit):
    if not 1 <= size <= limit or not data:
        raise GameAssetError('limit', 'Invalid System 4 zlib size')
    try:
        stream = zlib.decompressobj()
        decoded = stream.decompress(data, size + 1)
    except zlib.error as error:
        raise GameAssetError('compression', 'Invalid System 4 zlib stream') from error
    if len(decoded) != size or not stream.eof or stream.unused_data or stream.unconsumed_tail:
        raise GameAssetError('compression', 'System 4 zlib stream is not exactly framed')
    return decoded
