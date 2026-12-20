# SPDX-License-Identifier: GPL-3.0-only
"""Steam 4245590. Bounded script MEMFS pair, RZ payload, TAT dialogue and choices."""

import os
import struct
import zlib
import unicodedata
from .reviewed import ReviewedTat
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from scriptneko.sdk import (
    Document,
    Unit,
    FormatError,
    GameAssetError,
    ArchiveIndex,
    ArchiveMember,
    ImageDocument,
    ImageFrame,
    decode_png_rgba,
    encode_rgba_png,
)

OWNER = "vn_cupid_ui"
BANKS = {
    "fsroot/common/script": (
        "6c833eacc3bf96ffdede8c6fab59672d8f4a4326e738c568ad423189094f1bb6",
        [[0, 1], [3, 31], [33, 77], [79, 125], [127, 140], [142, 144], [146, 152]],
    ),
}

def check(ok):
    if not ok:
        raise GameAssetError(
            "variant", "Unexpected Cupid Parasite pair, data bounds or replacement"
        )


def require(ok):
    if not ok:
        raise FormatError("structure", "Keep line count and preserve dialogue controls")


def rz(data):
    check(len(data) >= 8 and data[:2] == b"RZ")
    n = int.from_bytes(data[2:6], "big")
    check(0 < n <= 64 * 1024**2)
    obj = zlib.decompressobj()
    try:
        raw = obj.decompress(data[6:], n + 1)
    except zlib.error:
        raise GameAssetError("variant", "Invalid RZ stream") from None
    check(obj.eof and len(raw) == n and not obj.unused_data and not obj.unconsumed_tail)
    return raw


def pack(raw):
    return b"RZ" + len(raw).to_bytes(4, "big") + zlib.compress(raw)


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


class Pair:
    dialogue = ReviewedTat
    codec_id = OWNER + ":mem"
    api_version = 2
    batch_read_api_version = 1
    version = "1.0.0"
    can_write = True

    def validate_config(self, c):
        check(
            isinstance(c, Mapping)
            and set(c) == {"bank"}
            and type(c["bank"]) is str
            and c["bank"] in BANKS
        )

    def validate_context(self, c, *, context):
        self.validate_config(c)
        check(context.source_locale == "en")

    def snapshot(self, sources, c, context):
        self.validate_context(c, context=context)
        bank = c["bank"]
        signature, indices = BANKS[bank]
        meta, body = bank + ".memfs", bank + ".membody"
        check(set(sources) == {meta, body})
        a, b = sources[meta], sources[body]
        check(21 < size(a) <= 2**20 and 0 < size(b) <= 2**31)
        a.seek(0)
        data = a.read(size(a))
        masked = bytearray(data)
        off = 21
        rows = {}
        while data[off : off + 3] in (b"\xc8\x02\x20", b"\xc8\x02\x30"):
            fmt = "<II" if data[off + 2] == 32 else "<HH"
            width = struct.calcsize(fmt)
            check(off + 3 + width <= len(data) and len(rows) < 10000)
            pos, n = struct.unpack_from(fmt, data, off + 3)
            check(0 < n <= 64 * 1024**2 and pos + n <= size(b))
            struct.pack_into(fmt, masked, off + 3, 0, 0)
            rows[len(rows)] = pos, n, off + 3, fmt
            off += width + 4
        check(sha256(masked).hexdigest() == signature)
        prev = 0
        for pos, n, _, _ in sorted(rows.values()):
            check(pos == prev)
            prev += n
        check(prev == size(b))
        text = True
        members = []
        for i in (i for lo, hi in indices for i in range(lo, hi + 1)):
            pos, n, _, _ = rows[i]
            b.seek(pos)
            if text:
                head = b.read(6)
                check(head[:2] == b"RZ")
                n = int.from_bytes(head[2:6], "big")
                check(0 < n <= 2**20)
            members.append(
                ArchiveMember(f"p{i}", f"{i:05d}.tat", n)
            )
        return (
            ArchiveIndex(self.codec_id, tuple(members), sha256(data).digest()),
            rows,
            text,
            data,
            b,
        )

    def inspect(self, sources, c, *, context):
        return self.snapshot(sources, c, context)[0]

    def read_members(self, sources, index, keys, open_output, c, *, context):
        fresh, rows, text, data, b = self.snapshot(sources, c, context)
        check(
            fresh == index
            and fresh.state == index.state
            and type(keys) is tuple
            and len(keys) == len(set(keys))
        )
        for key in keys:
            member = fresh.member(key)
            pos, n, _, _ = rows[int(key[1:])]
            b.seek(pos)
            chunk = b.read(n)
            raw = rz(chunk) if text else chunk
            with open_output(key) as out:
                check(
                    all(distinct(out, f) for f in sources.values())
                    and len(raw) == member.size
                    and out.write(raw) == len(raw)
                )

    def read_member(self, sources, index, key, output, c, *, context):
        @contextmanager
        def target(_):
            yield output

        self.read_members(sources, index, (key,), target, c, context=context)

    def rebuild(self, sources, index, replacements, outputs, c, *, context):
        fresh, rows, text, data, b = self.snapshot(sources, c, context)
        check(
            fresh == index
            and fresh.state == index.state
            and set(outputs) == set(sources)
        )
        check(
            isinstance(replacements, Mapping)
            and set(replacements) <= {m.key for m in fresh.members}
        )
        meta, out = outputs[c["bank"] + ".memfs"], outputs[c["bank"] + ".membody"]
        check(distinct(meta, out) and not size(meta) and not size(out))
        check(
            all(
                distinct(o, f)
                for o in outputs.values()
                for f in [*sources.values(), *replacements.values()]
            )
        )
        table = bytearray(data)
        prev = 0
        for i, (pos, n, at, fmt) in sorted(rows.items(), key=lambda kv: kv[1][0]):
            key = f"p{i}"
            length = n
            if key in replacements:
                f = replacements[key]
                check(0 < size(f) <= 64 * 1024**2)
                f.seek(0)
                raw = f.read(size(f))
                b.seek(pos)
                original = b.read(n)
                if text:
                    codec = self.dialogue()
                    base = codec.parse(rz(original), {})
                    new = codec.parse(raw, {})
                    edits = {u.key: u.source for u in new.units}
                    check(codec.render(base, edits, {}) == raw)
                    packed = original if base.raw == raw else pack(raw)
                length = len(packed)
                check(out.write(packed) == length)
            else:
                copy(b, pos, n, out)
            check(
                prev + length <= 2**31 and (fmt == "<II" or max(prev, length) <= 65535)
            )
            struct.pack_into(fmt, table, at, prev, length)
            prev += length
        check(meta.write(table) == len(table) and size(out) == prev)



def setup(context):
    context.register_package_codec(Pair())
    context.register_format(ReviewedTat())
