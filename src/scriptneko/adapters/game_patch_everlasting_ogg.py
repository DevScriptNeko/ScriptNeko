# SPDX-License-Identifier: GPL-3.0-only
"""Read the bounded Steam opening Ogg container."""

from dataclasses import dataclass
from pathlib import Path
from struct import unpack_from
from zlib import crc32


STOCK_PATH = Path("game/video/opening.ogv")
STOCK_BYTES = 114_372_899
STOCK_SHA256 = "2fc8bfb324e858b716bbe331c11d93eeb31e8807d52c7c55912f8318606dab80"
INPUT_LIMIT = 256 * 1024**2
THEORA, VORBIS, SKELETON = b"\x80theora", b"\x01vorbis", b"fishead\0"
BIT_FLIP = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def require(condition, why):
    if not condition:
        raise ValueError(why)


def ogg_crc(page):
    result = crc32(page.translate(BIT_FLIP), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int.from_bytes(result.to_bytes(4, "little").translate(BIT_FLIP), "big")


@dataclass(frozen=True)
class Page:
    offset: int
    flags: int
    granule: int
    serial: int
    sequence: int
    laces: bytes
    body: bytes
    raw: bytes


def read_pages(path, limit=INPUT_LIMIT, *, check=lambda: None, page_limit=12_000, sequence_limit=10_000):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit,
            "Expected a bounded regular Ogg file")
    state = {}
    with path.open("rb") as source:
        while header := source.read(27):
            check()
            offset = source.tell() - len(header)
            require(len(header) == 27 and header[:5] == b"OggS\0", "Invalid Ogg header")
            flags = header[5]
            granule, serial, sequence, expected_crc = unpack_from("<qIII", header, 6)
            require(len(state) < 3 or serial in state, "Unexpected additional Ogg stream")
            require(sequence < sequence_limit and sum(item[1] for item in state.values()) < page_limit,
                    "Ogg page count exceeds the bound")
            previous_granule, next_seq, continued, ended = state.get(serial, (0, 0, False, False))
            require(not ended and sequence == next_seq and flags & ~7 == 0 and
                    bool(flags & 1) == continued and bool(flags & 2) == (sequence == 0),
                    "Unsupported Ogg logical stream transition")
            require(granule == -1 or granule >= previous_granule, "Non-monotonic granule")
            laces = source.read(header[26])
            body = source.read(sum(laces))
            require(len(laces) == header[26] and len(body) == sum(laces), "Truncated Ogg page")
            require(ogg_crc(header[:22] + bytes(4) + header[26:] + laces + body) == expected_crc,
                    "Ogg page CRC mismatch")
            next_continued = bool(laces and laces[-1] == 255)
            state[serial] = max(granule, previous_granule), sequence + 1, next_continued, bool(flags & 4)
            yield Page(offset, flags, granule, serial, sequence, laces, body, header + laces + body)
    require(state and all(not pending and eof for _, _, pending, eof in state.values()),
            "Ogg logical stream never reached a clean end")


def streams(pages):
    result = {}
    for page in pages:
        result.setdefault(page.serial, []).append(page)
    return result


def packets(pages):
    pending = bytearray()
    for page in pages:
        position = 0
        for length in page.laces:
            pending.extend(page.body[position:position + length])
            position += length
            if length < 255:
                yield bytes(pending)
                pending.clear()
    require(not pending, "Partial Ogg packet")



def read_varint(raw, start):
    result = 0
    for width in range(10):
        require(start < len(raw), "Truncated Skeleton integer")
        value = raw[start]
        start += 1
        result |= (value & 127) << (width * 7)
        if value & 128:
            return result, start
    raise ValueError("Oversized Skeleton integer")



def index_entries(raw):
    require(raw[:6] == b"index\0" and len(raw) >= 42, "Invalid Skeleton index packet")
    serial, count, denominator, first, last = unpack_from("<IQqqq", raw, 6)
    require(0 < count < 10_000 and denominator > 0 and first == 0 and last > first,
            "Unsupported Skeleton index metadata")
    entries = []
    position = 42
    offset = time = 0
    for _ in range(count):
        delta, position = read_varint(raw, position)
        elapsed, position = read_varint(raw, position)
        require(delta > 0, "Skeleton offsets must increase")
        offset += delta
        time += elapsed
        entries.append((offset, time))
    require(set(raw[position:]) <= {255} and time <= last, "Unexpected Skeleton index trailer")
    return serial, denominator, entries



def codecs(media):
    names = {}
    for serial, pages in media.items():
        first = next(packets(pages))
        kind = first[:8] if first.startswith(SKELETON) else first[:7]
        require(kind not in names, "Duplicate Ogg codec stream")
        names[kind] = serial
    return names


def theora_headers_and_frames(pages):
    media = list(packets(pages))
    require([packet[:7] for packet in media[:3]] == [THEORA, b"\x81theora", b"\x82theora"],
            "Missing Theora headers")
    require(len(media[0]) == 42 and all(not p or not p[0] & 128 for p in media[3:]),
            "Unexpected Theora identification or video packet")
    return media[:3], media[3:]


def frame_is_key(packet):
    return bool(packet and not packet[0] & 64)



def skeleton_headers(pages):
    headers = list(packets(pages))
    require(len(pages) == 5 and len(headers) == 6 and len(headers[0]) == 80
            and headers[0][:12] == SKELETON + b"\x04\x00\x00\x00"
            and all(header.startswith(b"fisbone\0") for header in headers[1:3])
            and all(header.startswith(b"index\0") for header in headers[3:5])
            and headers[-1] == b"" and pages[-1].flags == 4,
            "Unsupported Skeleton 4 layout")
    return headers[:5]

