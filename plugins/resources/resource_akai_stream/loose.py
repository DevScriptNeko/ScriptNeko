# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-layout Unity .resS planes, bounded by the edition-specific profile."""
from collections.abc import Mapping
from hashlib import sha256
import os

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .planes import planes


def check(ok):
    if not ok:
        raise GameAssetError('range', 'Unexpected Success HD texture ranges, stream or length')


def length(stream):
    stream.seek(0, 2)
    return stream.tell()


def distinct(a, b):
    if a is b:
        return False
    try:
        return not os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno()))
    except (AttributeError, OSError):
        return True


def chunks(stream, start, size):
    stream.seek(start)
    while size:
        part = stream.read(min(size, 65536))
        check(type(part) is bytes and 0 < len(part) <= min(size, 65536))
        yield part
        size -= len(part)


def extents(config):
    check(isinstance(config, Mapping) and set(config) == {'groups'})
    groups = config['groups']
    check(type(groups) in (tuple, list) and 1 <= len(groups) <= 128)
    spans = []
    pos = 0
    for layout in groups:
        rows = planes({'layout': layout})
        size = rows[-1][1]
        check(size <= 64*1024**2 and pos+size <= 256*1024**2)
        spans.append((pos, size))
        pos += size
    return tuple(spans)


class Streams:
    codec_id = 'resource_akai_stream:fixed-streams'
    version = '1.0.0'
    api_version = 1
    can_write = True

    def validate_config(self, config):
        extents(config)

    def inspect(self, source, config):
        spans = extents(config)
        size = sum(sp[1] for sp in spans)
        check(size == length(source))
        digest = sha256()
        for part in chunks(source, 0, size):
            digest.update(part)
        members = tuple(ArchiveMember(str(i), f'planes-{i:03}.dat', span, i)
                        for i, (_, span) in enumerate(spans))
        return ArchiveIndex(self.codec_id, members, (spans, digest.digest()))

    def read_member(self, source, index, key, output, config):
        check(type(index) is ArchiveIndex and index.codec_id == self.codec_id and distinct(source, output))
        spans = extents(config)
        check(spans == index.state[0] and length(source) == sum(sp[1] for sp in spans))
        ordinal = index.member(key).state
        check(type(ordinal) is int and 0 <= ordinal < len(spans) and str(ordinal) == key)
        for part in chunks(source, *spans[ordinal]):
            check(output.write(part) == len(part))

    def rebuild(self, source, index, replacements, output, config):
        check(isinstance(replacements, Mapping) and distinct(source, output) and length(output) == 0)
        fresh = self.inspect(source, config)
        check(fresh == index and fresh.state == index.state)
        spans = fresh.state[0]
        edits = dict(replacements)
        for key, stream in edits.items():
            check(distinct(source, stream) and distinct(output, stream))
            check(fresh.member(key).size == length(stream))
        for i, (start, size) in enumerate(spans):
            if str(i) in edits:
                stream = edits[str(i)]
                start = 0
                for pos, end, *_ in planes({'layout': config['groups'][i]}):
                    if pos > start:
                        check(b''.join(chunks(stream, start, pos-start)) ==
                              b''.join(chunks(source, spans[i][0]+start, pos-start)))
                    start = end
                start = 0
            else:
                stream = source
            for part in chunks(stream, start, size):
                check(output.write(part) == len(part))
