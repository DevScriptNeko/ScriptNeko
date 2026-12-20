# SPDX-License-Identifier: GPL-3.0-only
"""CRC32 of qualified UnityFS uncompressed content, not catalog rewriting.

Unity documents the optional AssetBundle CRC as a CRC-32 of the uncompressed
content. This helper is deliberately independent from catalog interpretation,
cache hashes and game-specific integrity checks. It does not certify that a
changed bundle or a modified catalog will be accepted by any game.
https://docs.unity3d.com/ScriptReference/AssetBundle.LoadFromMemoryAsync.html
"""
from hashlib import sha256
import zlib

from scriptneko.sdk import GameAssetError
from .archive import _size
from .bundle_textures import RangeReader
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT

_CHUNK = 65536


def _digest(source, codec, size):
    digest = sha256()
    for offset in range(0, size, _CHUNK):
        digest.update(codec._read(source, offset, min(_CHUNK, size - offset)))
    if _size(source) != size:
        raise GameAssetError('conflict', 'UnityFS source size changed during CRC calculation')
    return digest.digest()


def uncompressed_crc32(source, *, cancellation=None):
    """Return the CRC of a bounded, independently parsed plain UnityFS stream.

    Read the full source before and after to detect accidental changes. The
    caller must prevent concurrent writers; repeated hashes are not a lock.
    """
    codec = PlainUnityFSArchiveCodec(cancellation)
    index = codec.inspect(source, {'variant': VARIANT})
    size = index.state.size
    before = _digest(source, codec, size)
    # Recheck structural metadata after the initial fingerprint and before
    # using the virtual block map. Unknown formats fail in the normal parser.
    fresh = codec.inspect(source, {'variant': VARIANT})
    if fresh != index or fresh.state != index.state:
        raise GameAssetError('conflict', 'UnityFS structure changed during CRC calculation')
    reader = RangeReader(source, codec, fresh)
    value = 0
    for offset in range(0, fresh.state.expanded, _CHUNK):
        codec._check()
        value = zlib.crc32(reader.read(offset, min(_CHUNK, fresh.state.expanded - offset)), value)
    if _digest(source, codec, size) != before:
        raise GameAssetError('conflict', 'UnityFS source bytes changed during CRC calculation')
    return value & 0xffffffff
