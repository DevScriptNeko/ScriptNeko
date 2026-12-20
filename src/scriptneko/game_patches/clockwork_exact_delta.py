# SPDX-License-Identifier: GPL-3.0-only
"""Private 1.8.0 experiment for stock-relative copies shorter than a v2 block."""

from gzip import GzipFile
from hashlib import sha256
from struct import Struct
import zlib

from .errors import PatchError


ALGORITHM = 'sn-exact-stock-copy-gzip-v1'
PROFILE = ('profile_clockwork_ley_line:windows-en-ge3-rank-prepared-wmv3-v1', '1.5.0')
FILM = 'movie/opening.wmv'
STOCK = {'size': 64545312, 'sha256': '76cc190275de700c64b53aa7257b025ba9c4dba7db70013c6b221ba8f97aa6a1'}
PREPARED = {'size': 66216402, 'sha256': 'da0576efdbc233400fb7bc170f355dde989efddb66776517ff80ecad19fcce9d'}
RUNTIME = '1.9.0'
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
    return ((profile_id, profile_version) == PROFILE and name == path == FILM
            and stock == STOCK and wanted == PREPARED['size'])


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
    return (profile_id, profile_version) == PROFILE and name == path == FILM


def lane_limit(profile_id, profile_version):
    return int((profile_id, profile_version) == PROFILE)


def check_managed_manifest(profile, files, runtime_version, *, provisional=False):
    profile_id, version = profile['profile_id'], profile['profile_version']
    exact = [row for row in files if row['payload'] and row['payload']['algorithm'] == ALGORITHM]
    require(len(exact) == (1 if runtime_version == RUNTIME else 0), 'invalid_package')
    for row in exact:
        payload = row['payload']
        placeholder = provisional and payload['size'] == 0 and payload['sha256'] == '0' * 64
        require(applies(profile_id,version,row['name'],row['path'],row['original'],row['output']['size'])
                and row['output'] == PREPARED and (placeholder or 0 < payload['size'] <= 8 * 1024**2),
                'invalid_package')
    for row in files:
        if governed(profile_id,version,row['name'],row['path']) and row['original'] != row['output']:
            require(row in exact, 'invalid_package')
    return exact
