# SPDX-License-Identifier: GPL-3.0-only
"""Private exact-source KB2j prepared-window candidate."""
from dataclasses import dataclass
from hashlib import sha256
from mmap import ACCESS_READ, mmap
from struct import Struct, iter_unpack, pack_into


MIB = 1024**2
DONOR_LIMIT = 32 * MIB
OUTPUT_LIMIT = 160 * MIB
HEADER = Struct("<4s11I")
WORD = Struct("<I")


class InvalidWindow(ValueError):
    pass


def require(condition, detail):
    if not condition:
        raise InvalidWindow(detail)


@dataclass(frozen=True)
class Scope:
    stock_sha256: str
    stock_size: int
    count: int
    first: int
    end: int
    clock: tuple[int, int]
    flags: int
    audio_sha256: str
    nonempty_audio: int
    alternate_sha256: str
    filename: str

    @property
    def carrier(self):
        return f"USRDIR/movie/1280x720/{self.filename}"

    @property
    def untouched_sibling(self):
        return f"USRDIR/movie/1920x1080/{self.filename}"


SCOPES = {
    "970570": Scope("7fc50136290b5867ada8c359411a63d8378d78b4e47778f1ba5ec8771832ee94", 12031608,
        480, 0, 160, (10000000, 333333), 16, "aa812565f17c8d9066dd424bee8178ae6c5686c8cbc459ac3de0c038d111283f",
        382, "ad7a201a7a65f3f955f16e7f50811959a5e353dede37eef31825c3a2d5aacadf", "cc_TTL000a.bk2"),
    "930910": Scope("99b35a61f18ada31ed0cc879d3355a1817a3350e08293a240f616f9057d6e21f", 7024920,
        210, 0, 130, (5000000, 166833), 18, "8f817309221ea1c547301debedce66d78c3a7afdd8f8b8a7ab3285a48e17a198",
        158, "36467aec04d5b9e0563d1372e82cc94908cd1dd81ed09de44f0f80489e0efe62", "WDIMV_01A.bk2"),
    "970560": Scope("194ca016c63eb5d18c07cf2182aea3433838795579577c2e586a2e49240b7eef", 102665072,
        3499, 994, 1090, (30000, 1001), 18, "61fcf4f1ce5046bb165dd7c88bb466edc01567553bbca28ef6c1a5e2f9216db9",
        2901, "53c84d1127d44349255d3546efb6aa96fab8169124e8ea929b6458e80ac588db", "ar.bk2"),
}


@dataclass(frozen=True)
class Index:
    positions: tuple[int, ...]
    keyframes: tuple[bool, ...]
    table: int
    tracks: int

    def __len__(self):
        return len(self.keyframes)


def read_index(data, *, geometry, clock, flags, tracks, count, byte_limit):
    require(HEADER.size <= len(data) <= byte_limit, "KB2j carrier exceeds its byte bounds")
    magic, size, frames, largest, repeated, width, height, *tail = HEADER.unpack_from(data)
    numerator, denominator, mode, audio, _ = tail
    require(magic == b"KB2j", "The prepared route accepts KB2j only")
    require((width, height) == geometry and (numerator, denominator) == clock
            and mode == flags and audio == tracks, "KB2j geometry, clock, mode or audio differs")
    require(size + 8 == len(data) and frames == repeated == count and 0 < count <= 4096,
            "Invalid KB2j file or frame count")
    table = HEADER.size + 12 * tracks
    stop = table + 4 * count
    require(stop < len(data), "Truncated KB2j frame index")
    words = tuple(word for word, in iter_unpack("<I", data[table:stop]))
    positions = tuple(word & ~1 for word in words) + (len(data),)
    require(positions[0] >= stop and positions[-1] % 4 == 0 and words[0] & 1,
            "Invalid KB2j first frame or alignment")
    require(all(left < right and left % 4 == 0 for left, right in zip(positions, positions[1:])),
            "Invalid KB2j packet offsets")
    require(largest == max(right-left for left, right in zip(positions, positions[1:])),
            "Inconsistent KB2j maximum packet size")
    return Index(positions, tuple(bool(word & 1) for word in words), table, tracks)


def audio_end(data, left, right):
    require(left + WORD.size < right, "KB2j audio length or video payload missing")
    length, = WORD.unpack_from(data, left)
    start = left + WORD.size
    end = start + length
    require(end < right and (not length or length >= WORD.size) and end % 4 == 0,
            "Invalid KB2j audio packet bounds")
    return start, end


def check_stock(data, scope, *, geometry=(1280, 720)):
    require(len(data) == scope.stock_size and sha256(data).hexdigest() == scope.stock_sha256,
            "KB2j source differs from its qualified Steam file")
    native = read_index(data, geometry=geometry, clock=scope.clock, flags=scope.flags,
                        tracks=1, count=scope.count, byte_limit=OUTPUT_LIMIT)
    first, end = scope.first, scope.end
    require(0 <= first < end <= len(native) and native.keyframes[first]
            and (end == len(native) or native.keyframes[end]) and not any(native.keyframes[first + 1:end]),
            "Selected KB2j interval is not exactly one closed stock GOP")
    audio = sha256()
    hits = 0
    for left, right in zip(native.positions, native.positions[1:]):
        start, stop = audio_end(data, left, right)
        audio.update(data[start:stop])
        hits += stop > start
    require(audio.hexdigest() == scope.audio_sha256 and hits == scope.nonempty_audio,
            "KB2j encoded audio differs from its qualified stream")
    return native


def rebuild(stock_file, donor_file, target_file, scope, *, check=lambda: None, geometry=(1280, 720)):
    """Return exact old→new immutable spans for the existing shifted stock delta."""
    require(0 < donor_file.seek(0, 2) <= DONOR_LIMIT and stock_file.seek(0, 2) == scope.stock_size,
            "KB2j payload exceeds the prepared route byte bounds")
    with mmap(stock_file.fileno(), 0, access=ACCESS_READ) as stock, mmap(
            donor_file.fileno(), 0, access=ACCESS_READ) as donor:
        native = check_stock(stock, scope, geometry=geometry)
        prepared = read_index(donor, geometry=geometry, clock=scope.clock, flags=scope.flags,
                              tracks=0, count=scope.end-scope.first, byte_limit=DONOR_LIMIT)
        first, end = scope.first, scope.end
        keys = native.keyframes[:first] + prepared.keyframes + native.keyframes[end:]
        starts = native.positions
        offset = starts[0]
        header = bytearray(stock[:offset])
        copies = [(0, 0, 4), (16, 16, native.table - 16)]
        if first:
            copies.append((offset, offset, starts[first]-offset))
        largest = 0
        target_file.write(header)
        for frame, key in enumerate(keys):
            check()
            left, right = starts[frame:frame + 2]
            pack_into("<I", header, native.table + 4*frame, offset | key)
            if first <= frame < end:
                _, audio_stop = audio_end(stock, left, right)
                donor_start, donor_end = prepared.positions[frame-first:frame-first+2]
                prefix = stock[left:audio_stop]
                payload = donor[donor_start:donor_end]
                copies.append((left, offset, len(prefix)))
                target_file.write(prefix)
                target_file.write(payload)
                length = len(prefix) + len(payload)
            else:
                if frame == end:
                    copies.append((left, offset, len(stock)-left))
                target_file.write(stock[left:right])
                length = right-left
            offset += length
            largest = max(largest, length)
            require(offset <= OUTPUT_LIMIT, "Prepared KB2j output exceeds its byte bound")
        pack_into("<I", header, 4, offset - 8)
        pack_into("<I", header, 12, largest)
        target_file.seek(0)
        target_file.write(header)
        target_file.flush()
        return tuple(copies)
