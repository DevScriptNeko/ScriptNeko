# SPDX-License-Identifier: GPL-3.0-only
"""Butterfly's Poison (Steam 2249450). Preserve each physical allocation."""

from collections.abc import Mapping
from hashlib import sha256
import struct
import os
import unicodedata
from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    GameAssetError,
    Document,
    Unit,
    FormatError,
)

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

OWNER = "vn_butterfly_pak"
BANKS = {
    "BGCG.PAK": (
        176551936,
        6144,
        160,
        52,
        2048,
        "580e37e03fe5222c82bfec5657d702eb8538a1ae98271186a704e7039f39c2b3",
        [[0, 159, "cz4-v1"]],
    ),
    "CHARCG.PAK": (
        454713344,
        194560,
        4677,
        44,
        2048,
        "b19f587325975aa189a3d39899d4d78265ad035b8c9a37e0c1edf3e7692fae68",
        [[0, 4676, "cz4-v1"]],
    ),
    "EVENTCG.PAK": (
        218251264,
        6144,
        250,
        56,
        2048,
        "42b309cf722b239679b34ebca3b8e1205769d0a002abde22ef1d30079c6562fc",
        [[0, 249, "cz4-v1"]],
    ),
    "GENCG.PAK": (
        147757056,
        6144,
        202,
        44,
        2048,
        "d12f5535e5bafc814c1fb25dc5900615fe7e4cb95f3ef5dc3c6c143f7b88bde5",
        [[0, 201, "cz3-v1"]],
    ),
    "MANUAL.PAK": (
        18094080,
        4096,
        117,
        44,
        2048,
        "7f97df533eca8293548d26bd414951b26a18d65d95f7185dccc8c27a5d0682d9",
        [[0, 116, "cz1-v1"]],
    ),
    "OTHCG.PAK": (
        66324480,
        6144,
        190,
        44,
        2048,
        "3800ad55b2185861220991c1fc31cd14a65cb6785abaf0cf2100892eb0d48379",
        [[0, 97, "cz3-v1"], [98, 187, "loopers512"], [188, 189, "cz3-v1"]],
    ),
    "OTHCG2.PAK": (
        6176768,
        6144,
        190,
        44,
        2048,
        "2beff032997b3c484d2c056d6da8f944d7f13c1311426e5433bd8837abb19820",
        [[98, 187, "cz3-v1"]],
    ),
    "PARTS.PAK": (
        15140864,
        10240,
        355,
        44,
        2048,
        "0fb1e394322e4fda05ffdd57d3aa4f1ee9fc26b6f596a797ce27c70615118b04",
        [
            [7, 8, "cz4-v1"],
            [9, 9, "cz1-v1"],
            [10, 12, "cz4-v1"],
            [13, 14, "cz3-v1"],
            [15, 15, "cz4-v1"],
            [16, 16, "cz1-v1"],
            [17, 24, "cz4-v1"],
            [25, 25, "cz1-v1"],
            [26, 47, "cz4-v1"],
            [48, 53, "cz1-v1"],
            [54, 55, "cz3-v1"],
            [56, 67, "cz4-v1"],
            [68, 75, "cz1-indexed8-tag248-v1"],
            [76, 165, "cz4-v1"],
            [166, 167, "cz3-v1"],
            [168, 324, "cz4-v1"],
            [325, 325, "cz1-v1"],
            [326, 328, "cz4-v1"],
            [329, 330, "cz3-v1"],
            [331, 354, "cz4-v1"],
        ],
    ),
    "PARTS2.PAK": (
        1122304,
        10240,
        357,
        44,
        2048,
        "8cb48db653e1c494c21630dd7405917c012f175a9afecc39a5934d1f79e6c46f",
        [
            [15, 15, "cz4-v1"],
            [79, 165, "cz4-v1"],
            [174, 233, "cz4-v1"],
            [236, 290, "cz4-v1"],
            [295, 321, "cz4-v1"],
            [339, 356, "cz4-v1"],
        ],
    ),
    "PARTS3.PAK": (
        2486272,
        10240,
        357,
        44,
        2048,
        "e3b568574a83dcb4e91ce0c52be09ea12701ea129218fefcb8e61e788d4342cf",
        [
            [9, 9, "cz4-v1"],
            [16, 16, "cz4-v1"],
            [25, 25, "cz4-v1"],
            [48, 53, "cz4-v1"],
            [68, 75, "cz4-v1"],
            [325, 325, "cz4-v1"],
        ],
    ),
    "SCRIPT.PAK": (
        4515004,
        1776,
        97,
        40,
        4,
        "f9a9ee637264f3f6ac705976230b707fd70552e494f465c25203f93946265e10",
        [[0, 84, "scene"]],
    ),
    "SYSCG.PAK": (
        42590208,
        10240,
        460,
        44,
        2048,
        "6423073c593bb87e3f106cfc15d605448cefefc8ee771b058ce71fd12824670a",
        [
            [0, 160, "loopers512"],
            [161, 162, "cz4-v1"],
            [163, 163, "cz1-v1"],
            [164, 384, "loopers512"],
            [385, 386, "cz3-v1"],
            [387, 387, "cz1-v1"],
            [388, 395, "cz4-v1"],
            [396, 397, "rgba"],
            [398, 401, "cz4-v1"],
            [402, 402, "cz3-v1"],
            [403, 403, "cz1-v1"],
            [404, 405, "cz4-v1"],
            [406, 406, "loopers512"],
            [407, 408, "cz3-v1"],
            [409, 410, "cz4-v1"],
            [411, 414, "rgba"],
            [415, 415, "cz1-v1"],
            [416, 416, "cz3-v1"],
            [417, 419, "cz4-v1"],
            [420, 421, "rgba"],
            [422, 423, "cz4-v1"],
            [424, 427, "rgba"],
            [428, 433, "cz1-indexed8-tag248-v1"],
            [434, 434, "cz1-v1"],
            [435, 439, "cz1-indexed8-tag248-v1"],
            [440, 440, "cz4-v1"],
            [441, 442, "cz3-v1"],
            [443, 450, "cz4-v1"],
            [451, 452, "cz3-v1"],
            [453, 459, "cz4-v1"],
        ],
    ),
    "SYSCG2.PAK": (
        15747072,
        4096,
        115,
        44,
        2048,
        "7a2b877d5f431aa2f349496996f1d7d2e9a49a77d13375554a03cc225bcc59a5",
        [[0, 114, "cz1-v1"]],
    ),
    "SYSCG3.PAK": (
        31004672,
        10240,
        460,
        44,
        2048,
        "707604a6bf61b827566ab1e32272d35dfd78c34b690ca9bba459b63d03d8684f",
        [
            [0, 160, "cz4-v1"],
            [163, 384, "cz4-v1"],
            [394, 395, "rgba"],
            [402, 402, "cz3-v1"],
            [406, 406, "cz4-v1"],
            [411, 412, "rgba"],
            [420, 421, "rgba"],
            [428, 439, "cz4-v1"],
        ],
    ),
}


def check(ok):
    if not ok:
        raise GameAssetError(
            "variant", "Unexpected Butterfly bank layout or replacement"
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


class Bank:
    codec_id = OWNER + ":bank"
    api_version = batch_read_api_version = 1
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(c):
        check(
            isinstance(c, Mapping)
            and set(c) == {"bank"}
            and type(c["bank"]) is str
            and c["bank"] in BANKS
        )

    def inspect(self, stream, c):
        self.validate_config(c)
        bank = c["bank"]
        length, header, count, table, block, signature, groups = BANKS[bank]
        actual = size(stream)
        check(
            actual == length
            if block == 4
            else length <= actual <= 4 * 1024**3 and actual % block == 0
        )
        stream.seek(0)
        data = bytearray(stream.read(header))
        check(len(data) == header)
        occupied = []
        rows = []
        for i in range(count):
            at = table + 8 * i
            offset, n = struct.unpack_from("<II", data, at)
            start = offset * block
            if n:
                check(header <= start and start + n <= actual)
                occupied.append((start, start + n))
            label = next((name for lo, hi, name in groups if lo <= i <= hi), None)
            if label:
                check(n)
                if label != "scene":
                    data[at : at + 8] = bytes(8)
                rows.append(ArchiveMember(f"p{i}", f"{label}-{i:05d}.bin", n, start))
        check(sha256(data).hexdigest() == signature)
        occupied.sort()
        check(all(a[1] <= b[0] for a, b in zip(occupied, occupied[1:])))
        return ArchiveIndex(self.codec_id, tuple(rows), actual)

    def verified(self, stream, index, c):
        fresh = self.inspect(stream, c)
        check(
            type(index) is ArchiveIndex
            and index == fresh
            and index.state == fresh.state
            and all(
                a.state == b.state
                for a, b in zip(index.members, fresh.members, strict=True)
            )
        )
        return fresh

    def read_member(self, stream, index, key, out, c):
        m = self.verified(stream, index, c).member(key)
        check(distinct(stream, out))
        copy(stream, m.state, m.size, out)

    def read_members(self, stream, index, keys, open_output, c):
        items = self.verified(stream, index, c)
        check(
            type(keys) is tuple
            and len(keys) <= len(items.members)
            and len(keys) == len(set(keys))
        )
        for key in keys:
            m = items.member(key)
            with open_output(key) as out:
                check(distinct(stream, out))
                copy(stream, m.state, m.size, out)

    def rebuild(self, stream, index, replacements, out, c):
        fresh = self.verified(stream, index, c)
        check(
            isinstance(replacements, Mapping)
            and distinct(stream, out)
            and not size(out)
        )
        fixed = dict(replacements)
        check(set(fixed) <= {m.key for m in fresh.members})
        total, header, count, table, block, *_ = BANKS[c["bank"]]
        stream.seek(0)
        data = bytearray(stream.read(header))
        check(len(data) == header and not out.tell())
        rows = []
        total = fresh.state
        pos = total
        for m in fresh.members:
            if m.key not in fixed:
                continue
            f = fixed[m.key]
            n = size(f)
            check(distinct(f, out) and distinct(f, stream))
            if block == 4:
                check(n == m.size)
            else:
                check(0 < n <= 256 * 1024**2)
                struct.pack_into(
                    "<II", data, table + 8 * int(m.key[1:]), pos // block, n
                )
                rows.append((pos, n, f))
                pos += ((n + block - 1) // block) * block
                check(pos <= 4 * 1024**3)
                continue
            rows.append((m.state, n, f))
        check(out.write(data) == header)
        prev = header
        for start, n, f in rows:
            check(prev <= start)
            if start <= total:
                copy(stream, prev, start - prev, out)
            else:
                check(out.write(bytes(start - prev)) == start - prev)
            copy(f, 0, n, out)
            prev = start + n
        if prev <= total:
            copy(stream, prev, total - prev, out)
        else:
            check(out.write(bytes(pos - prev)) == pos - prev)
        check(size(out) == pos)


def require(ok):
    if not ok:
        raise FormatError(
            "layout", "Unsupported script field, control marker or encoded byte length"
        )


def literal(raw, p, end, encoding):
    require(p + 2 <= end)
    count = struct.unpack_from("<H", raw, p)[0]
    width = 1 if encoding == "utf-8" else 2
    n = 65536 - count if width == 1 else count * 2
    a = p + 2
    b = a + n
    require(count and b + width <= end and raw[b : b + width] == bytes(width))
    try:
        text = raw[a:b].decode(encoding)
    except UnicodeError:
        raise FormatError("layout", "Invalid native text") from None
    require("\x00" not in text)
    return b + width, (a, b, text, encoding)


def marker_layout(text, encoding):
    """Preserve native control bytes at the same encoded offsets."""
    result = []
    position = offset = 0
    while position < len(text):
        ch = text[position]
        require(ch == "\n" or not unicodedata.category(ch).startswith("C"))
        require(ch not in "@\\{}<>%")
        if ch in "$#[]\n":
            n = 1
            if ch == "$":
                require(position + 1 < len(text) and text[position + 1] in "32dbCA[/]")
                n = 2
            while position + n < len(text) and text[position+n] in "0123456789":
                n += 1
            ch = text[position:position+n]
            result.append((offset, ch))
        offset += len(ch.encode(encoding))
        position += len(ch)
    return result


class Dialogue:
    format_id = OWNER + ":dialogue"
    api_version = 1
    version = "1.0.0"

    @staticmethod
    def validate_config(c):
        require(
            isinstance(c, Mapping)
            and set(c) == {"locale"}
            and c["locale"] in ("ja", "en")
        )

    def parse(self, raw, c):
        self.validate_config(c)
        require(type(raw) is bytes and 4 <= len(raw) <= 4 * 1024**2)
        p = 0
        units, spans = [], []
        while p < len(raw):
            require(p + 4 <= len(raw))
            n, op, flags = struct.unpack_from("<HBB", raw, p)
            end = p + n
            require(flags in (0, 1, 3) and op < 140 and end + (n % 2) <= len(raw))
            start = p + 4 + {0: 0, 1: 2, 3: 4}[flags]
            require(start <= end)
            if op in (36, 40):
                off, ja = literal(raw, start + (2 if op == 36 else 8), end, "utf-16-le")
                off, en = literal(raw, off, end, "utf-8" if op == 36 else "utf-16-le")
                require(end - off == (5 if op == 36 else 4))
                a, b, text, enc = ja if c["locale"] == "ja" else en
                actor = ""
                if text.startswith("@"):
                    require(op == 36 and text.count("@") == 2)
                    _, actor, text = text.split("@")
                    require(actor and text)
                    a += len(("@" + actor + "@").encode(enc))
                require("@" not in text)
                spans.append((a, b, enc))
                units.append(
                    Unit(
                        key=f"op{op}-{p}", source=text, speaker=actor, order=len(units)
                    )
                )
            p = end + n % 2
        require(units)
        return Document(self.format_id, raw, tuple(units), tuple(spans))

    def render(self, document, translations, c):
        require(type(document) is Document and isinstance(translations, Mapping))
        doc = self.parse(document.raw, c)
        require(
            document == doc
            and document.state == doc.state
            and set(translations) <= {u.key for u in doc.units}
        )
        result = bytearray(doc.raw)
        for u, (a, b, enc) in zip(doc.units, doc.state, strict=True):
            target = translations.get(u.key, u.source)
            require(type(target) is str)
            if target == u.source:
                continue
            require(len(target) <= b - a)
            require(marker_layout(target, enc) == marker_layout(u.source, enc))
            encoded = target.encode(enc)
            require(len(encoded) == b - a)
            result[a:b] = encoded
        output = bytes(result)
        require(
            [(u.key, u.speaker, u.source) for u in self.parse(output, c).units]
            == [
                (u.key, u.speaker, translations.get(u.key, u.source)) for u in doc.units
            ]
        )
        return output


class Rgba:
    codec_id = OWNER + ":rgba"
    api_version = 1
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(c):
        check(isinstance(c, Mapping) and not c)

    def decode(self, raw, c):
        self.validate_config(c)
        check(type(raw) is bytes and len(raw) >= 512 and raw[:4] == b"CZ0\x00")
        header, w, h, depth = struct.unpack_from("<IHHH", raw, 4)
        check(header == 512 and not any(raw[32:512]) and depth == 32)
        check(0 < w <= 2048 and 0 < h <= 2048 and len(raw) == 512 + 4 * w * h)
        frame = ImageFrame("canvas", encode_rgba_png(w, h, raw[512:]), w, h)
        return ImageDocument(self.codec_id, raw, (frame,), sha256(raw).digest())

    def encode(self, doc, replacements, c):
        check(
            type(doc) is ImageDocument
            and isinstance(replacements, Mapping)
            and set(replacements) <= {"canvas"}
        )
        canonical = self.decode(doc.raw, c)
        check(canonical == doc and canonical.state == doc.state)
        if not replacements:
            return doc.raw
        w, h, pixels = decode_png_rgba(replacements["canvas"])
        frame = canonical.frames[0]
        check((w, h) == (frame.width, frame.height))
        return doc.raw[:512] + pixels


def setup(context):
    context.register_image_codec(Rgba())
    context.register_format(Dialogue())
    context.register_archive_codec(Bank())
