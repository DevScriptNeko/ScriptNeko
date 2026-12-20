# SPDX-License-Identifier: GPL-3.0-only
"""Private 1.8.0 experiment for stock-relative copies shorter than a v2 block."""

from gzip import GzipFile
from hashlib import sha256
from struct import Struct
import zlib

from .errors import PatchError


ALGORITHM = 'sn-exact-stock-copy-gzip-v1'
PROFILE_ID = 'profile_gierki_distant_memorajo_combined:base-default-lang-ui-webp-v3'
PROFILE_VERSION = '1.3.0'
SOURCE = 'game/archive.rpa'
STOCK = {'size': 820598915, 'sha256': '6130dc8d735b08892edaa88811dc0ec29ec0e35ed05a1d17e139fbea685e25f1'}
RUNTIME = '1.8.0'
HIGHWAY = ('profile_gierki_highway_blossoms_graphics:steam-windows-exact-en-boot-stock-v12', '1.13.0')
HIGHWAY_STOCK = {'game/media/NamiTools-ElanBootLogo-HBlossoms-Akemi-1080p60.mkv': {'size': 6678018, 'sha256': '618607d90ccf1ac61d9f73d69a7e968e157ad9f207d422f8676b45cf89f517b9'}, 'game/media/NamiTools-ElanBootLogo-HBlossoms-Akemi-1080p120.mkv': {'size': 9947588, 'sha256': 'b32486f3f5ab62f57d4f4d47bc6ffb2ac07683bd9ec295003e007166d0726a56'}, 'game/media/NamiTools-ElanBootLogo-HBlossoms-Akemi-2160p60.mkv': {'size': 17116228, 'sha256': '7c1f977310e868c245822582b3b6ad009b5470a5819ed38cf343d147657965ac'}, 'game/media/NamiTools-ElanBootLogo-HBlossoms-Akemi-2160p120.mkv': {'size': 27053492, 'sha256': '4322e8efa434a5da7b9d2476b85da42038626484d8bf04da06d14de8e63f5375'}}
MAGIC = b'SNED\x02\r\n\0'
HEADER = Struct('<8sQQI')
ENTRY = Struct('<QI')
CHUNK = 1024**2
MAX_ADDED = 256 * 1024**2
MAX_ARCHIVE = STOCK['size'] + MAX_ADDED
MAX_LITERALS = 128 * 1024**2
MAX_WIRE = MAX_LITERALS + 8 * 1024**2
MAX_COMMANDS = 128000


def applies(profile_id, profile_version, name, path, stock, wanted):
    if (profile_id, profile_version) == HIGHWAY:
        return name == path and name in HIGHWAY_STOCK and stock == HIGHWAY_STOCK[name] and stock['size'] <= wanted <= 67108864
    return ((profile_id, profile_version) == (PROFILE_ID, PROFILE_VERSION)
            and name == path == SOURCE and stock == STOCK and STOCK['size'] < wanted <= MAX_ARCHIVE)


def require(condition, code):
    if not condition:
        raise PatchError(code)


def exact(stream, count, code='invalid_payload'):
    raw = stream.read(count)
    require(len(raw) == count, code)
    return raw


def operations(original_size, output_size, ranges):
    require(0 < original_size <= output_size <= MAX_ARCHIVE, 'invalid_outputs')
    require(type(ranges) is tuple and 0 < len(ranges) < MAX_COMMANDS, 'invalid_outputs')
    result = []
    cursor, literals = 0, 0
    for source, target, length in ranges:
        require(0 < length <= MAX_ARCHIVE and 0 <= source <= original_size - length
                and cursor <= target <= output_size - length, 'invalid_outputs')
        if target > cursor:
            literals += target - cursor
            result.append((b'A', cursor, target - cursor))
        result.append((b'C', source, length))
        cursor = target + length
    if cursor < output_size:
        literals += output_size - cursor
        result.append((b'A', cursor, output_size - cursor))
    require(0 < len(result) <= MAX_COMMANDS and literals <= MAX_LITERALS, 'invalid_outputs')
    return result


def chunks(count, checkpoint):
    while count:
        if checkpoint:
            checkpoint()
        size = min(count, CHUNK)
        yield size
        count -= size


def encode(original, target, output, original_size, output_size, ranges, checkpoint, progress):
    steps = operations(original_size, output_size, ranges)
    baseline = sha256()
    for count in chunks(original_size, checkpoint):
        baseline.update(exact(original, count, 'source_changed'))
    require(not original.read(1), 'source_changed')
    revised, done = sha256(), 0
    with GzipFile(fileobj=output, mode='wb', filename='', mtime=0) as wire:
        wire.write(HEADER.pack(MAGIC, original_size, output_size, len(steps)))
        for code, offset, length in steps:
            wire.write(code + ENTRY.pack(offset, length))
            if code == b'C':
                original.seek(offset)
            for count in chunks(length, checkpoint):
                raw = exact(target, count, 'output_changed')
                if code == b'C':
                    require(exact(original, count, 'source_changed') == raw, 'output_changed')
                else:
                    wire.write(raw)
                revised.update(raw)
            done += length
            if progress:
                progress(done)
        require(not target.read(1), 'output_changed')
        wire.write(b'E')
    return {'original_sha256': baseline.hexdigest(), 'output_sha256': revised.hexdigest()}


def decode(original, payload, output, original_size, output_size, checkpoint=None, progress=None):
    require(0 < original_size <= output_size <= MAX_ARCHIVE, 'invalid_payload')
    checksum, done, literals = sha256(), 0, 0
    try:
        with GzipFile(fileobj=payload, mode='rb') as wire:
            magic, old, new, command_count = HEADER.unpack(exact(wire, HEADER.size))
            require((magic, old, new) == (MAGIC, original_size, output_size)
                    and 0 < command_count <= MAX_COMMANDS, 'invalid_payload')
            for _ in range(command_count):
                code = exact(wire, 1)
                offset, length = ENTRY.unpack(exact(wire, ENTRY.size))
                require(0 < length <= output_size - done, 'invalid_payload')
                if code == b'C':
                    require(offset <= original_size - length, 'invalid_payload')
                    original.seek(offset)
                else:
                    require(code == b'A' and offset == done and length <= MAX_LITERALS - literals,
                            'invalid_payload')
                    literals += length
                for count in chunks(length, checkpoint):
                    raw = exact(original if code == b'C' else wire, count)
                    checksum.update(raw)
                    output.write(raw)
                done += length
                if progress:
                    progress(done)
            require(done == output_size and wire.read(2) == b'E', 'invalid_payload')
    except (OSError, EOFError, zlib.error) as error:
        raise PatchError('invalid_payload') from error
    return {'size': done, 'sha256': checksum.hexdigest()}

def governed(profile_id, profile_version, name, path):
    return (profile_id, profile_version) == HIGHWAY and name == path and name in HIGHWAY_STOCK


def lane_limit(profile_id, profile_version):
    return 4 if (profile_id, profile_version) == HIGHWAY else 1


def check_managed_manifest(profile, files, runtime_version):
    profile_id, version = profile['profile_id'], profile['profile_version']
    exact = [row for row in files if row['payload'] and row['payload']['algorithm'] == ALGORITHM]
    if runtime_version == RUNTIME:
        require(1 <= len(exact) <= lane_limit(profile_id, version), 'invalid_package')
    else:
        require(not exact, 'invalid_package')
    for row in exact:
        require(applies(profile_id,version,row['name'],row['path'],row['original'],row['output']['size']),
                'invalid_package')
        maximum = 66 * 1024**2 if (profile_id, version) == HIGHWAY else MAX_WIRE
        size = row['payload']['size']
        require(type(size) is int and 0 <= size <= maximum, 'invalid_package')
    for row in files:
        if governed(profile_id,version,row['name'],row['path']) and row['original'] != row['output']:
            require(row in exact, 'invalid_package')
    return exact
