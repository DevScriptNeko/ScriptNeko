# SPDX-License-Identifier: GPL-3.0-only
"""Steam 2314820: verified sharedassets0 pair and exact image projections."""

from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
import struct
import os
from PIL import Image
from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    ImageDocument,
    ImageFrame,
    GameAssetError,
    encode_rgba_png,
    decode_png_rgba,
)
from . import bc7, cast, mirror

OWNER = "vn_hihiru_pack"
DATA = "HiraHiraHihiru_Data/sharedassets0.assets"
SIDE = DATA + ".resS"
HEADER = 35760
BASE = 163919920
START = 140286432
BC7 = {
    39: (38273024, 4096, 4096),
    40: (55050240, 4096, 4096),
    41: (71827456, 2048, 512),
}
LOGO = {
    99: (
        91448,
        86458048,
        23188,
        "566e1db88a2ef78a9bc034bc54d1623ee44b8747957ced91d7f554c0c14151e0",
    ),
    164: (
        102064,
        101309840,
        22919,
        "cb770a423c93bf708f279eb7674950028e0df25766b9213a021a58492c1b487d",
    ),
}
INLINE = {
    181: (
        104792,
        124,
        4096,
        1,
        "0b1b9c216d0811db2e48f10525d946548e232115ad51c5a337a2a0a5cfe6f0cf",
    ),
    182: (
        16882152,
        132,
        8192,
        1,
        "23f53450df24545fd2ed1df4bad2c574b70f98112df2b2371401a319fbbe4a9e",
    ),
    353: (
        208896,
        100,
        2048,
        4,
        "9c26e1f76cbb31a7518af40e2db013f8a87bcf1b0d882fdd8c705d2c09d70dad",
    ),
}
ROWS = [
    [0, 35, 16777216, 4096, 4096, 1, 1],
    [16777216, 36, 16777216, 4096, 4096, 1, 1],
    [33554432, 37, 4194304, 2048, 2048, 1, 12],
    [37748736, 38, 524288, 1024, 512, 1, 12],
    [72876032, 42, 4194304, 2048, 2048, 1, 12],
    [77070336, 43, 21844, 64, 64, 7, 4],
    [77092192, 44, 5460, 32, 32, 6, 4],
    [77097664, 45, 5460, 32, 32, 6, 4],
    [77103136, 46, 5460, 32, 32, 6, 4],
    [77108608, 47, 5460, 32, 32, 6, 4],
    [77114080, 48, 3600, 60, 60, 1, 12],
    [77117680, 49, 12524, 101, 31, 1, 4],
    [77130208, 51, 30208, 118, 64, 1, 4],
    [77160416, 52, 54756, 117, 117, 1, 4],
    [77215184, 53, 236292, 679, 87, 1, 4],
    [77451488, 54, 242736, 1167, 52, 1, 4],
    [77694224, 55, 14400, 120, 120, 1, 12],
    [77708624, 56, 1704960, 1920, 222, 1, 4],
    [79413584, 57, 54756, 117, 117, 1, 4],
    [79468352, 58, 924, 7, 33, 1, 4],
    [79469280, 59, 14400, 120, 120, 1, 12],
    [79483680, 60, 1764, 21, 21, 1, 4],
    [79485456, 61, 54756, 117, 117, 1, 4],
    [79540224, 62, 54756, 117, 117, 1, 4],
    [79594992, 63, 54756, 117, 117, 1, 4],
    [79649760, 65, 56644, 119, 119, 1, 4],
    [79706416, 66, 8464, 92, 92, 1, 12],
    [79714880, 67, 14400, 120, 120, 1, 12],
    [79729280, 69, 2073600, 1920, 1080, 1, 12],
    [81802880, 70, 56644, 119, 119, 1, 4],
    [81859536, 71, 160, 4, 10, 1, 4],
    [81859696, 72, 15520, 388, 10, 1, 4],
    [81875216, 73, 8464, 92, 92, 1, 12],
    [81883680, 74, 900, 15, 15, 1, 4],
    [81884592, 75, 1712640, 1920, 223, 1, 4],
    [83597232, 76, 54756, 117, 117, 1, 4],
    [83652000, 77, 8464, 92, 92, 1, 12],
    [83660464, 78, 3600, 60, 60, 1, 12],
    [83664064, 79, 10000, 50, 50, 1, 4],
    [83674064, 80, 3600, 60, 60, 1, 12],
    [83677664, 81, 14400, 120, 120, 1, 12],
    [83692064, 82, 54756, 117, 117, 1, 4],
    [83746832, 83, 15520, 388, 10, 1, 4],
    [83762352, 84, 54756, 117, 117, 1, 4],
    [83817120, 85, 14400, 120, 120, 1, 12],
    [83831520, 86, 14400, 120, 120, 1, 12],
    [83845920, 87, 54756, 117, 117, 1, 4],
    [83900688, 88, 14400, 120, 120, 1, 12],
    [83915088, 89, 2259952, 1031, 548, 1, 4],
    [86175040, 90, 54756, 117, 117, 1, 4],
    [86229808, 91, 56644, 119, 119, 1, 4],
    [86286464, 92, 120, 3, 10, 1, 4],
    [86286592, 93, 56644, 119, 119, 1, 4],
    [86343248, 94, 35280, 210, 42, 1, 4],
    [86378528, 95, 56644, 119, 119, 1, 4],
    [86435184, 96, 8464, 92, 92, 1, 12],
    [86443648, 97, 14400, 90, 40, 1, 4],
    [86481248, 100, 14400, 120, 120, 1, 12],
    [86495648, 101, 8464, 92, 92, 1, 12],
    [86504112, 102, 14400, 120, 120, 1, 12],
    [86518512, 103, 4096, 32, 32, 1, 4],
    [86522608, 104, 3600, 60, 60, 1, 12],
    [86526208, 105, 54756, 117, 117, 1, 4],
    [86580976, 106, 14400, 120, 120, 1, 12],
    [86595376, 107, 3600, 60, 60, 1, 12],
    [86598976, 108, 3600, 60, 60, 1, 12],
    [86602576, 109, 6144, 48, 32, 1, 4],
    [86608720, 110, 14400, 120, 120, 1, 12],
    [86623120, 112, 2073600, 1920, 1080, 1, 12],
    [88696720, 113, 3600, 60, 60, 1, 12],
    [88700320, 114, 13208, 127, 26, 1, 4],
    [88713536, 115, 14400, 120, 120, 1, 12],
    [88727936, 116, 192, 8, 8, 1, 3],
    [88728128, 117, 8464, 92, 92, 1, 12],
    [88736592, 118, 3364, 29, 29, 1, 4],
    [88739968, 119, 28900, 85, 85, 1, 4],
    [88768880, 120, 1024, 8, 32, 1, 4],
    [88769904, 121, 2062280, 946, 545, 1, 4],
    [90832192, 122, 14400, 120, 120, 1, 12],
    [90846592, 123, 54756, 117, 117, 1, 4],
    [90901360, 124, 54756, 117, 117, 1, 4],
    [90956128, 125, 56644, 119, 119, 1, 4],
    [91012784, 126, 14400, 120, 120, 1, 12],
    [91027184, 127, 28800, 120, 60, 1, 4],
    [91055984, 128, 56644, 119, 119, 1, 4],
    [91112640, 129, 21872, 128, 128, 8, 12],
    [91134512, 130, 4106440, 1378, 745, 1, 4],
    [95240960, 131, 54756, 117, 117, 1, 4],
    [95295728, 132, 16384, 64, 64, 1, 4],
    [95312112, 133, 8160, 60, 34, 1, 4],
    [95320272, 134, 56644, 119, 119, 1, 4],
    [95376928, 135, 17400, 58, 75, 1, 4],
    [95394336, 136, 7744, 88, 88, 1, 12],
    [95402080, 137, 56644, 119, 119, 1, 4],
    [95458736, 138, 57600, 160, 120, 1, 3],
    [95516336, 139, 8464, 92, 92, 1, 12],
    [95524800, 140, 2062280, 946, 545, 1, 4],
    [97587088, 141, 14400, 120, 120, 1, 12],
    [97601488, 142, 54756, 117, 117, 1, 4],
    [97656256, 143, 8464, 92, 92, 1, 12],
    [97664720, 144, 60, 2, 10, 1, 3],
    [97664784, 145, 56644, 119, 119, 1, 4],
    [97721440, 146, 12524, 101, 31, 1, 4],
    [97733968, 147, 56644, 119, 119, 1, 4],
    [97790624, 148, 54756, 117, 117, 1, 4],
    [97845392, 149, 54756, 117, 117, 1, 4],
    [97900160, 150, 2073600, 1920, 1080, 1, 12],
    [99973760, 151, 56644, 119, 119, 1, 4],
    [100030416, 152, 54756, 117, 117, 1, 4],
    [100085184, 153, 54756, 117, 117, 1, 4],
    [100139952, 154, 1548, 9, 43, 1, 4],
    [100141504, 155, 14400, 120, 120, 1, 12],
    [100155904, 156, 942720, 480, 491, 1, 4],
    [101098624, 157, 3600, 60, 60, 1, 12],
    [101102224, 158, 54756, 117, 117, 1, 4],
    [101156992, 159, 54756, 117, 117, 1, 4],
    [101211760, 160, 54756, 117, 117, 1, 4],
    [101266528, 161, 14400, 120, 120, 1, 12],
    [101280928, 162, 28900, 85, 85, 1, 4],
    [101332768, 165, 192, 8, 8, 1, 3],
    [101332960, 166, 15376, 62, 62, 1, 4],
    [101348336, 167, 14400, 120, 120, 1, 12],
    [101362736, 168, 2073600, 1920, 1080, 1, 12],
    [103436336, 169, 95040, 22, 1080, 1, 4],
    [103531376, 170, 3364, 29, 29, 1, 4],
    [103534752, 171, 8464, 92, 92, 1, 12],
    [103543216, 172, 8464, 92, 92, 1, 12],
    [103551680, 173, 6708, 43, 39, 1, 4],
    [103558400, 174, 14400, 120, 120, 1, 12],
    [103572800, 175, 14400, 120, 120, 1, 12],
    [103587200, 176, 8464, 92, 92, 1, 12],
    [103595664, 177, 2073600, 1920, 1080, 1, 12],
    [105669264, 178, 14160, 118, 30, 1, 4],
    [105683424, 180, 1048576, 1024, 1024, 1, 1],
    [106732000, 183, 16777216, 4096, 4096, 1, 1],
    [123509216, 184, 16777216, 4096, 4096, 1, 1],
]


def check(ok):
    if not ok:
        raise GameAssetError(
            "variant", "Unexpected Hihiru Steam member, object offset or image layout"
        )


def distinct(a, b):
    if a is b:
        return False
    try:
        return not os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno()))
    except OSError, ValueError, AttributeError:
        return True


def size(f):
    pos = f.tell()
    f.seek(0, 2)
    length = f.tell()
    f.seek(pos)
    return length


def copy(f, offset, n, out):
    f.seek(offset)
    while n:
        step = min(n, 1024**2)
        block = f.read(step)
        check(len(block) == step and out.write(block) == step)
        n -= step


def read(f, start, n):
    f.seek(start)
    raw = f.read(n)
    check(len(raw) == n)
    return raw


def variant(c, known):
    check(
        isinstance(c, Mapping)
        and set(c) == {"path"}
        and type(c["path"]) is int
        and c["path"] in known
    )
    return known[c["path"]]


class Pair:
    codec_id = OWNER + ":shared"
    version = "1.0.0"
    api_version = 2
    batch_read_api_version = 1
    can_write = True

    @staticmethod
    def validate_config(c):
        check(isinstance(c, Mapping) and not c)

    def validate_context(self, c, *, context):
        self.validate_config(c)
        check(context.source_locale in ("en", "ja", "zh"))

    def inspect(self, sources, c, *, context):
        self.validate_context(c, context=context)
        check(set(sources) == {DATA, SIDE})
        data, side = sources[DATA], sources[SIDE]
        d, z = size(data), size(side)
        check(BASE <= d <= 768 * 1024**2 and START <= z <= 512 * 1024**2)
        head = bytearray(read(data, 0, HEADER))
        check(struct.unpack_from(">Q", head, 24)[0] == d)
        at, n = struct.unpack_from("<QI", head, 30476)
        at += HEADER
        check(
            (at == 157749352 and n == 6134920)
            or (BASE <= at and at % 8 == 0 and at + n <= d and 1000 < n <= 48 * 1024**2)
        )
        mp, ml = struct.unpack_from("<QI", head, 6524)
        mp += HEADER
        check(
            (mp == 84036240 and ml == 82068)
            or (
                BASE <= mp
                and mp % 8 == 0
                and 12 < ml <= 8 * 1024**2 + 16
                and mp + ml <= d
            )
        )
        check(mp + ml <= at or at + n <= mp)
        head[6524:6536] = bytes(12)
        head[24:32] = bytes(8)
        head[30476:30488] = bytes(12)
        check(
            sha256(head).hexdigest()
            == "22288e0c6fbcf996f82521a034e4104aa0e36eca4d1c6a87b8c6dea5d4769b1f"
        )
        members = [ArchiveMember("script", "book.bin", n + cast.BOOT, (DATA, at))]
        for i in (181, 182):
            start, start_pixel, w, bpp, _ = INLINE[i]
            members.append(
                ArchiveMember(
                    f"f{i}",
                    f"font-{i}.tex",
                    w * w * bpp + start_pixel + 16,
                    (DATA, start),
                )
            )
        for start, i, n, w, h, levels, fmt in ROWS:
            members.append(
                ArchiveMember(
                    f"p{i}", f"g{w}-{h}-{levels}-{fmt}-p{i}.tex", n, (SIDE, start)
                )
            )
        for i, (start, w, h) in BC7.items():
            members.append(ArchiveMember(f"p{i}", f"bc7-{i}.tex", w * h, (SIDE, start)))
        for i, (position, original, oldsize, digest) in LOGO.items():
            header = bytearray(read(data, position, 148))
            start, length = struct.unpack_from("<QI", header, 104)
            check(length == struct.unpack_from("<I", header, 32)[0])
            header[32:36] = bytes(4)
            header[104:116] = bytes(12)
            check(sha256(header).hexdigest() == digest)
            check(
                (start == original and length == oldsize)
                or (
                    START <= start
                    and start % 16 == 0
                    and 0 < length <= 8 * 1024**2
                    and start + length <= z
                )
            )
            members.append(
                ArchiveMember(f"p{i}", f"logo-{i}.crn", length, (SIDE, start))
            )
        for bank in (DATA, SIDE):
            spans = sorted(
                (m.state[1], m.state[1] + m.size) for m in members if m.state[0] == bank
            )
            check(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))
        return ArchiveIndex(self.codec_id, tuple(members), (d, z))

    def verify(self, sources, index, c, context):
        fresh = self.inspect(sources, c, context=context)
        check(
            type(index) is ArchiveIndex
            and fresh == index
            and fresh.state == index.state
            and all(
                a.state == b.state
                for a, b in zip(fresh.members, index.members, strict=True)
            )
        )
        return fresh

    def read_members(self, sources, index, keys, open_output, c, *, context):
        fresh = self.verify(sources, index, c, context)
        check(
            type(keys) is tuple
            and len(keys) <= len(fresh.members)
            and len(keys) == len(set(keys))
        )
        for key in keys:
            m = fresh.member(key)
            bank, start = m.state
            with open_output(key) as out:
                check(all(distinct(out, f) for f in sources.values()))
                if key == "script":
                    boot = read(sources[DATA], cast.START, cast.BOOT)
                    cast.roles(boot)
                    check(out.write(boot) == cast.BOOT)
                    copy(sources[bank], start, m.size - cast.BOOT, out)
                else:
                    copy(sources[bank], start, m.size, out)

    def read_member(self, sources, index, key, out, c, *, context):
        @contextmanager
        def target(_):
            yield out

        self.read_members(sources, index, (key,), target, c, context=context)

    def rebuild(self, sources, index, replacements, outputs, c, *, context):
        fresh = self.verify(sources, index, c, context)
        check(
            isinstance(replacements, Mapping)
            and set(outputs) == set(sources)
            and set(replacements) <= {m.key for m in fresh.members}
        )
        check(distinct(outputs[DATA], outputs[SIDE]))
        check(
            all(
                not size(o)
                and not o.tell()
                and all(
                    distinct(o, f) for f in [*sources.values(), *replacements.values()]
                )
                for o in outputs.values()
            )
        )
        lengths = dict(zip((DATA, SIDE), fresh.state))
        edits = {DATA: [], SIDE: []}
        from io import BytesIO

        for key, f in sorted(replacements.items()):
            m = fresh.member(key)
            bank, start = m.state
            n = size(f)
            check(0 < n <= 128 * 1024**2)
            if key == "script":
                check(cast.BOOT < n <= cast.BOOT + 48 * 1024**2)
                check(
                    read(f, 0, cast.BOOT) == read(sources[DATA], cast.START, cast.BOOT)
                )
                n -= cast.BOOT
                f = BytesIO(read(f, cast.BOOT, n))
                if context.source_locale == "ja":
                    old = read(sources[DATA], start, m.size - cast.BOOT)
                    mp, ml = struct.unpack("<QI", read(sources[DATA], 6524, 12))
                    mp += HEADER
                    body = read(sources[DATA], mp, ml)
                    updated = mirror.rewrite(body, old, f.getvalue())
                    if body != updated:
                        if ml != len(updated):
                            mp = (lengths[DATA] + 7) & ~7
                            lengths[DATA] = mp + len(updated)
                            edits[DATA].append(
                                (
                                    6524,
                                    12,
                                    BytesIO(
                                        struct.pack("<QI", mp - HEADER, len(updated))
                                    ),
                                )
                            )
                        edits[DATA].append((mp, len(updated), BytesIO(updated)))
                if n != m.size - cast.BOOT:
                    start = (lengths[DATA] + 7) & ~7
                    lengths[DATA] = start + n
                    edits[DATA].extend(
                        [
                            (30476, 12, BytesIO(struct.pack("<QI", start - HEADER, n))),
                        ]
                    )
            elif key in ("p99", "p164"):
                check(n <= 8 * 1024**2 and read(f, 0, 2) == b"Hx")
                if n != m.size:
                    start = (lengths[SIDE] + 15) & ~15
                    lengths[SIDE] = start + n
                    position = LOGO[int(key[1:])][0]
                    edits[DATA].extend(
                        [
                            (position + 32, 4, BytesIO(struct.pack("<I", n))),
                            (position + 104, 12, BytesIO(struct.pack("<QI", start, n))),
                        ]
                    )
            else:
                check(n == m.size)
            edits[bank].append((start, n, f))
        if lengths[DATA] != fresh.state[0]:
            edits[DATA].append((24, 8, BytesIO(struct.pack(">Q", lengths[DATA]))))
        check(lengths[DATA] <= 768 * 1024**2 and lengths[SIDE] <= 512 * 1024**2)
        for bank in (DATA, SIDE):
            source = sources[bank]
            out = outputs[bank]
            end = size(source)
            prev = 0
            for start, n, f in sorted(edits[bank], key=lambda t: t[0]):
                check(prev <= start)
                if prev < end:
                    copy(source, prev, min(start, end) - prev, out)
                gap = start - max(prev, end)
                if gap > 0:
                    check(gap < 16 and out.write(bytes(gap)) == gap)
                copy(f, 0, n, out)
                prev = start + n
            if prev < end:
                copy(source, prev, end - prev, out)
            check(size(out) == lengths[bank])


def tiles(w, h):
    for y in range(0, h, 2048):
        for x in range(0, w, 2048):
            yield f"tile-{x}-{y}", (x, y, min(w, x + 2048), min(h, y + 2048))


class ImageCodec:
    version = "1.0.0"
    api_version = 1
    can_write = True
    parallel_decode = True

    def validate_config(self, c):
        variant(c, self.known)

    def decode(self, raw, c):
        check(type(raw) is bytes)
        layout = variant(c, self.known)
        if self.known is BC7:
            _, w, h = layout
            check(len(raw) == w * h)
            img = Image.frombytes("RGBA", (w, h), bc7.decode(raw, w, h))
        else:
            _, at, w, bpp, pin = layout
            h = w
            check(
                len(raw) == at + w * h * bpp + 16
                and sha256(raw[:at] + raw[-16:]).hexdigest() == pin
            )
            img = Image.frombytes("L" if bpp == 1 else "RGBA", (w, h), raw[at:-16])
        frames = []
        for key, (x, y, r, b) in tiles(w, h):
            part = img.crop((x, h - b, r, h - y)).transpose(
                Image.Transpose.FLIP_TOP_BOTTOM
            )
            if part.mode == "L":
                rgba = Image.new("RGBA", part.size, "white")
                rgba.putalpha(part)
                part = rgba
            frames.append(
                ImageFrame(key, encode_rgba_png(*part.size, part.tobytes()), *part.size)
            )
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, doc, replacements, c):
        check(type(doc) is ImageDocument and isinstance(replacements, Mapping))
        base = self.decode(doc.raw, c)
        check(doc == base and set(replacements) <= {f.frame_id for f in base.frames})
        layout = variant(c, self.known)
        if self.known is BC7:
            _, w, h = layout
        else:
            _, at, w, bpp, _ = layout
            h = w
        result = bytearray(base.raw)
        for key, (x, y, r, b) in tiles(w, h):
            if key not in replacements:
                continue
            u, v, pixels = decode_png_rgba(replacements[key])
            check((u, v) == (r - x, b - y))
            image = Image.frombytes("RGBA", (u, v), pixels).transpose(
                Image.Transpose.FLIP_TOP_BOTTOM
            )
            if self.known is BC7:
                stride = w * 4
                width = u * 4
                start = (h - b) // 4 * stride + x * 4
                rows = v // 4
                before = b"".join(
                    base.raw[i : i + width]
                    for i in range(start, start + stride * rows, stride)
                )
                replacement = bc7.encode(before, u, v, image.tobytes(), lambda: None)
            else:
                stride = w * bpp
                width = u * bpp
                start = at + (h - b) * stride + x * bpp
                rows = v
                if bpp == 1:
                    check(image.getextrema()[:3] == ((255, 255),) * 3)
                    image = image.getchannel("A")
                replacement = image.tobytes()
            check(len(replacement) == width * rows)
            for j in range(rows):
                i = start + j * stride
                result[i : i + width] = replacement[j * width : (j + 1) * width]
        return bytes(result)


class Inline(ImageCodec):
    codec_id = OWNER + ":inline"
    known = INLINE


class Block(ImageCodec):
    codec_id = OWNER + ":bc7"
    known = BC7


def setup(context):
    context.register_format(cast.Cast())
    context.register_package_codec(Pair())
    context.register_image_codec(Inline())
    context.register_image_codec(Block())
