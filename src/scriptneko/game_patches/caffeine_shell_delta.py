# SPDX-License-Identifier: GPL-3.0-only
"""Encode two source-pinned Caffeine icon resources as stock-relative XOR patches."""

from gzip import GzipFile
from hashlib import sha256
from struct import iter_unpack, pack, unpack_from

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_patches.delta import MAGIC, _check, _xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError, decode_png_rgba


PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-shell-and-source-speakers', '1.8.0')
COMPATIBLE = frozenset({PROFILE, ('profile_caffeine_victorias_legacy_graphics:windows-base-opaque-prepared-webm', '1.9.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-expanded-opaque-vp8', '1.10.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-opaque-vp8-final-pictures', '1.11.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-route-speakers', '1.12.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-kikai-wordmark', '1.13.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-camera-continuation-speakers', '1.14.0')})
CAPACITY = 82_128
CARRIERS = {
    'Caffeine_Victorias_Legacy.exe': (
        99_328, '25daaac945a35d3ac4ff15c0db402b3cca77bfb3d58d72a901999a708c92c579', 13_472),
    'lib/windows-i686/Caffeine_Victorias_Legacy.exe': (
        100_864, 'e57776028109caaf362387e46aee32f030ce342f9537b6820a966d762b8a2470', 15_080),
}
BY_SIZE = {entry[0]: entry[1:] for entry in CARRIERS.values()}


def applies(profile, name, path):
    if (canonical_profile_id(profile.get('profile_id')), profile.get('version')) not in COMPATIBLE or not CARRIERS.keys() & {name, path}:
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def checksum(raw, at):
    total = sum(word for word, in iter_unpack('<H', raw[:at] + raw[at + 4:]))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return total + len(raw)


def encode(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    expected = BY_SIZE.get(original_size)
    if expected is None or original_size != output_size:
        raise PatchError('invalid_outputs')
    pin, start = expected
    _check(checkpoint)
    stock = original.read(original_size + 1)
    if len(stock) != original_size or sha256(stock).hexdigest() != pin:
        raise PatchError('source_changed')
    checksum_at = unpack_from('<I', stock, 0x3c)[0] + 24 + 64
    _check(checkpoint)
    edited = target.read(output_size + 1)
    end = start + CAPACITY
    if (len(edited) != output_size or stock[:checksum_at] != edited[:checksum_at]
            or stock[checksum_at + 4:start] != edited[checksum_at + 4:start] or stock[end:] != edited[end:]
            or checksum(edited, checksum_at) != unpack_from('<I', edited, checksum_at)[0]):
        raise PatchError('output_changed')
    try:
        width, height, _ = decode_png_rgba(edited[start:end])
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    if (width, height) != (256, 256):
        raise PatchError('output_changed')
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0) as stream:
        stream.write(MAGIC + pack('<QQ', original_size, output_size))
        stream.write(b'X' + pack('<QI', 0, original_size))
        stream.write(_xor(stock, edited))
        stream.write(b'E')
    if progress:
        progress(output_size)
    return {'original_sha256': pin, 'output_sha256': sha256(edited).hexdigest()}
