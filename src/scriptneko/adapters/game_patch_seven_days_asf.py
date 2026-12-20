# SPDX-License-Identifier: GPL-3.0-only
"""Read the bounded, unprotected ASF structure used by Seven Days movies."""

from struct import unpack_from
from uuid import UUID

from scriptneko.sdk import GameAssetError


HEADER = UUID("75b22630-668e-11cf-a6d9-00aa0062ce6c").bytes_le
DATA = UUID("75b22636-668e-11cf-a6d9-00aa0062ce6c").bytes_le
PROPERTIES = UUID("8cabdca1-a947-11cf-8ee4-00c00c205365").bytes_le
EXTENSION = UUID("5fbf03b5-a92e-11cf-8ee3-00c00c205365").bytes_le
STREAM = UUID("b7dc0791-a9b7-11cf-8ee6-00c00c205365").bytes_le
PROTECTED_OR_SIGNED = frozenset(UUID(value).bytes_le for value in (
    "2211b3fb-bd23-11d2-b4b7-00a0c955fc6e",
    "298ae614-2622-4c17-b935-dae07ee9289c",
    "43058533-6981-49e6-9b74-ad12cb86d58c",
    "2211b3fc-bd23-11d2-b4b7-00a0c955fc6e",
))
MAX_TAIL_OBJECTS = 4096


def require(valid):
    if not valid:
        raise GameAssetError("invalid", "Expected bounded, unprotected Seven Days ASF media")


def object_at(data, start, limit):
    require(start + 24 <= len(data))
    kind = data[start:start + 16]
    size, = unpack_from("<Q", data, start + 16)
    end = start + size
    require(size >= 24 and end <= limit and kind not in PROTECTED_OR_SIGNED)
    return kind, end


def objects(data, start, end):
    while start < end:
        kind, stop = object_at(data, start, end)
        yield kind, start, stop
        start = stop


def playback_duration(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        prefix = stream.read(30)
        kind, end = object_at(prefix, 0, size)
        require(kind == HEADER and 30 <= end <= 64 * 1024 and prefix[28:30] == bytes((1, 2)))
        header = prefix + stream.read(end - len(prefix))
        require(len(header) == end)
        kind, data_end = object_at(stream.read(24), 0, size - end)
        require(kind == DATA)
        stream.seek(end + data_end)
        for _ in range(MAX_TAIL_OBJECTS):
            start = stream.tell()
            if start == size:
                break
            _, length = object_at(stream.read(24), 0, size - start)
            stream.seek(start + length)
        require(stream.tell() == size)

    count = 0
    duration = None
    streams = 0
    for kind, start, stop in objects(header, 30, end):
        count += 1
        if kind == EXTENSION:
            require(start + 46 <= stop and start + 46 + unpack_from("<I", header, start + 42)[0] == stop)
            for _ in objects(header, start + 46, stop):
                pass
        elif kind == STREAM:
            require(start + 78 <= stop and not (unpack_from("<H", header, start + 72)[0] & 0x8000))
            streams += 1
        elif kind == PROPERTIES:
            require(duration is None and stop - start == 104)
            length, _, _, play, _, preroll = unpack_from("<6Q", header, start + 40)
            require(length == size)
            duration = play - preroll * 10_000
    require(count == unpack_from("<I", header, 24)[0] and streams == 2 and duration is not None)
    return duration
