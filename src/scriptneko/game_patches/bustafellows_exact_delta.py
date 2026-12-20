# SPDX-License-Identifier: GPL-3.0-only
"""Bounded stock-relative copies for the BUSTAFELLOWS priority sidecar."""

from gzip import GzipFile
from hashlib import sha256
from struct import Struct
import zlib

from .errors import PatchError


ALGORITHM = 'sn-exact-stock-copy-gzip-v1'
PROFILE = ('profile_bustafellows_localization:windows-1494470-en-priority-mp4-v7', '1.7.0')
SOURCE = 'BUSTAFELLOWS_Data/sharedassets0.resource'
STOCK = {'size': 112904760, 'sha256': '17bd9e751f13d92da1e78e3be32ea25243dc15ba45be93ebfa34181a0f466129'}
RUNTIME = '1.10.0'
MAGIC = b'SNED\x02\r\n\0'
HEADER = Struct('<8sQQI')
ENTRY = Struct('<QI')
CHUNK = 1024**2
MAX_ARCHIVE = STOCK['size']
MAX_LITERALS = 16 * 1024**2
MAX_WIRE = MAX_LITERALS + 8 * 1024**2
MAX_COMMANDS = 128000


def applies(profile_id, profile_version, name, path, stock, wanted):
    return (governed(profile_id, profile_version, name, path) and stock == STOCK and wanted == stock['size'])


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
    return (profile_id, profile_version) == PROFILE and name == path == SOURCE


def lane_limit(profile_id, profile_version):
    return int((profile_id, profile_version) == PROFILE)


def check_managed_manifest(profile, files, runtime_version, *, provisional=False):
    profile_id, version = profile['profile_id'], profile['profile_version']
    matches = [row for row in files if row['payload'] and row['payload']['algorithm'] == ALGORITHM]
    require(len(matches) == int(runtime_version == RUNTIME), 'invalid_package')
    for row in matches:
        payload = row['payload']
        require(applies(profile_id, version, row['name'], row['path'], row['original'], row['output']['size'])
                and row['original'] != row['output'], 'invalid_package')
        placeholder = provisional and payload['size'] == 0 and payload['sha256'] == '0' * 64
        require(placeholder or (type(payload['size']) is int and 0 < payload['size'] < STOCK['size'] // 10),
                'invalid_package')
    for row in files:
        if governed(profile_id, version, row['name'], row['path']) and row['original'] != row['output']:
            require(row in matches, 'invalid_package')
    return matches
