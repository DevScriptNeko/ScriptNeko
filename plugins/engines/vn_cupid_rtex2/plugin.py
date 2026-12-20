# SPDX-License-Identifier: GPL-3.0-only
"""Additional tag 2 banks of the exact 4245590 MEMFS installation."""
import os
import struct
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from scriptneko.sdk import (ArchiveIndex, ArchiveMember, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)
from .banks import BANKS
from .common import check, pack, rz, OWNER
from .tiled import TiledTexture, pixels

class Texture:
    codec_id = OWNER + ":rtex2"
    api_version = 1
    version = "1.0.0"
    can_write = True

    def validate_config(self, c):
        check(isinstance(c, Mapping) and not c)

    def decode(self, raw, c):
        self.validate_config(c)
        check(
            type(raw) is bytes and 40 <= len(raw) <= 64 * 1024**2 and raw[:4] == b"RTEX"
        )
        w, h, x, y, depth, n, tag, stride = struct.unpack_from("<4H4I", raw, 8)
        check(
            0 < w <= x <= 4096
            and 0 < h <= y <= 4096
            and x * y <= 16000000
            and depth == 32
            and tag == 2
            and stride == 4 * x
            and n + 32 == len(raw)
        )
        pixels = rz(raw[32:])
        check(len(pixels) == stride * y)
        frame = ImageFrame("canvas", encode_rgba_png(x, y, pixels), x, y)
        return ImageDocument(self.codec_id, raw, (frame,), sha256(raw).digest())

    def encode(self, doc, replacements, c):
        check(
            type(doc) is ImageDocument
            and isinstance(replacements, Mapping)
            and set(replacements) <= {"canvas"}
        )
        original = self.decode(doc.raw, c)
        check(doc == original and doc.state == original.state)
        if not replacements:
            return doc.raw
        x, y, pixels = decode_png_rgba(replacements["canvas"])
        frame = original.frames[0]
        check((x, y) == (frame.width, frame.height))
        if pixels == rz(doc.raw[32:]):
            return doc.raw
        packed = pack(pixels)
        return doc.raw[:20] + struct.pack("<I", len(packed)) + doc.raw[24:32] + packed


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


def take(f, length):
    data = []
    while length:
        n = min(length, 1024**2)
        block = f.read(n)
        check(len(block) == n)
        data.append(block)
        length -= n
    return b"".join(data)


def emit(f, raw):
    for start in range(0, len(raw), 1024**2):
        chunk = raw[start:start + 1024**2]
        check(f.write(chunk) == len(chunk))
    return len(raw)


class Pair:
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
        signature, indices, large = BANKS[bank]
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
        members = []
        for i in (i for lo, hi in indices for i in range(lo, hi + 1)):
            pos, n, _, _ = rows[i]
            b.seek(pos)
            head = b.read(38)
            check(len(head) == 38 and head[:4] == b'RTEX' and head[32:34] == b'RZ')
            w, h, x, y, depth, packed_size, tag, stride = struct.unpack_from('<4H4I', head, 8)
            check(0 < w <= x <= 4096 and 0 < h <= y <= 4096 and depth == 32 and tag == 2)
            check(stride == x * 4 and packed_size + 32 == n and int.from_bytes(head[34:38],'big') == stride * y)
            check((w, h, x, y) == (4096,) * 4 if i in large else x * y <= 16000000)
            ext = 'rtex4096' if i in large else 'rtex'
            members.append(ArchiveMember(f'p{i}', f'{i:05d}.{ext}', n))
        return (
            ArchiveIndex(self.codec_id, tuple(members), sha256(data).digest()),
            rows,
            large,
            data,
            b,
        )

    def inspect(self, sources, c, *, context):
        return self.snapshot(sources, c, context)[0]

    def read_members(self, sources, index, keys, open_output, c, *, context):
        fresh, rows, large, data, b = self.snapshot(sources, c, context)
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
            chunk = take(b,n)
            raw = chunk
            with open_output(key) as out:
                check(
                    all(distinct(out, f) for f in sources.values())
                    and len(raw) == member.size
                    and emit(out,raw) == len(raw)
                )

    def read_member(self, sources, index, key, output, c, *, context):
        @contextmanager
        def target(_):
            yield output

        self.read_members(sources, index, (key,), target, c, context=context)

    def padding(self, bank, pos):
        return 0

    def verify_change(self, i, large, raw):
        if i in large:
            pixels(raw)
        else:
            Texture().decode(raw, {})

    def rebuild(self, sources, index, replacements, outputs, c, *, context):
        fresh, rows, large, data, b = self.snapshot(sources, c, context)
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
            padding = self.padding(c['bank'], prev)
            if padding:
                check(out.write(bytes(padding)) == padding)
                prev += padding
            key = f"p{i}"
            length = n
            if key in replacements:
                f = replacements[key]
                check(0 < size(f) <= 64 * 1024**2)
                f.seek(0)
                raw = take(f,size(f))
                b.seek(pos)
                original = take(b,n)
                check(original[:20] == raw[:20] and original[24:32] == raw[24:32])
                self.verify_change(i, large, raw)
                packed = raw
                length = len(packed)
                check(emit(out,packed) == length)
            else:
                copy(b, pos, n, out)
            check(
                prev + length <= 2**31 and (fmt == "<II" or max(prev, length) <= 65535)
            )
            struct.pack_into(fmt, table, at, prev, length)
            prev += length
        check(meta.write(table) == len(table) and size(out) == prev)



def setup(context):
    from .cursor import CupidPointer
    context.register_image_codec(CupidPointer())
    from .indexed import IndexedPair, Channels
    context.register_package_codec(IndexedPair())
    context.register_image_codec(Channels())
    context.register_package_codec(Pair())
    context.register_image_codec(Texture())
    context.register_image_codec(TiledTexture())
