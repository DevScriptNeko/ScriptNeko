# SPDX-License-Identifier: GPL-3.0-only
"""Verified UTF-8 Unity worksheet cells in the local Hira Hira Hihiru script."""

from collections.abc import Mapping
from hashlib import sha256
from struct import Struct
import re
from scriptneko.sdk import Document, Unit, FormatError

FMT = "vn_hihiru_book:dialogue"
PIN = {
    "zh": "276e6054c485d705dc88fd701dce91da3b733ec8457878d6d4ff9ba39fe631aa",
    "en": "ebbd495ddd22250d67979539569cb3cbc1fde97c4b2a6f47c30ebfaa6996d914",
    "ja": "7a860cdabfbcb26060cfcdd896283a67e05c424c36da5c491687f0961c69cb59",
}
EXPECTED = {"zh": 12809, "en": 12807, "ja": 13228}
HEAD = "Command Arg1 Arg2 Arg3 Arg4 Arg5 Arg6 WaitType Text PageCtrl Voice WindowType English Chinese".split()
U32 = Struct("<I")
TAG = re.compile(r"<[^<>]{1,128}>|[<>\\{}\[\]@#$%\x00-\x1f\x7f]")
N = 36
OFFSETS = (64, 60) + (144,) * 13 + (228,) + (144,) * 20


def need(ok):
    if not ok:
        raise FormatError(
            "variant", "Unexpected Hihiru worksheet or modified engine controls"
        )


def read(data, at):
    need(at + 4 <= len(data))
    n = U32.unpack_from(data, at)[0]
    end = at + 4 + n
    stop = end + (-end % 4)
    need(n <= 65536 and stop <= len(data) and not any(data[end:stop]))
    try:
        return data[at + 4 : end].decode(), stop
    except UnicodeError as e:
        raise FormatError("encoding", "Invalid UTF-8 cell") from e


def unpack(data, lang):
    need(type(data) is bytes and 1000 < len(data) <= 48 * 1024**2)
    at = 80
    column = {"en": 12, "ja": 8, "zh": 13}[lang]
    units = []
    spans = []
    h = sha256()
    anchor = 0
    for sheet in range(N):
        at += OFFSETS[sheet]
        need(at + 4 <= len(data))
        count = U32.unpack_from(data, at)[0]
        at += 4
        need(1 <= count <= 5000)
        for i in range(count):
            need(at + 8 <= len(data))
            cols = U32.unpack_from(data, at + 4)[0]
            need(cols <= 14)
            at += 8
            row = []
            for col in range(cols):
                start = at
                val, at = read(data, at)
                row.append(val)
                if i and col == column and val:
                    need(
                        row[0] in ("", "Selection")
                        and len(units) < EXPECTED[lang]
                        and val.strip()
                    )
                    choice = row[0] == "Selection"
                    # Keep source speaker references verbatim. Choice destinations are not actors.
                    actor = None if choice else row[1] or None
                    key = f"{'choice' if choice else 'text'}-{sheet:02d}-{i:04d}"
                    h.update(data[anchor:start])
                    h.update(
                        b"\xff"
                        + b"\0".join(t.encode() for t in TAG.findall(val))
                        + b"\xff"
                    )
                    anchor = at
                    units.append(Unit(key, val, speaker=actor, order=len(units)))
                    spans.append((start, at))
            if not i:
                need(row == HEAD)
            at += 8
    h.update(data[anchor:])
    need(h.hexdigest() == PIN[lang] and len(units) == EXPECTED[lang])
    return tuple(units), tuple(spans)


class Book:
    api_version = 1
    format_id = FMT
    version = "1.0.0"

    @staticmethod
    def validate_config(c):
        need(
            isinstance(c, Mapping)
            and set(c) == {"locale"}
            and type(c["locale"]) is str
            and c["locale"] in PIN
        )

    def parse(self, data, c):
        self.validate_config(c)
        units, spans = unpack(data, c["locale"])
        return Document(FMT, data, units, spans)

    def render(self, doc, changes, c):
        need(type(doc) is Document and isinstance(changes, Mapping))
        base = self.parse(doc.raw, c)
        need(base == doc and set(changes) <= {u.key for u in base.units})
        out = bytearray()
        at = 0
        expected = []
        for u, (start, stop) in zip(base.units, base.state, strict=True):
            text = changes.get(u.key, u.source)
            need(
                type(text) is str
                and 0 < len(text) <= 65536
                and text.strip()
                and TAG.findall(text) == TAG.findall(u.source)
            )
            value = text.encode()
            need(len(value) <= 65536 and len(out) + len(value) <= 48 * 1024**2)
            out.extend(base.raw[at:start])
            out.extend(U32.pack(len(value)) + value + bytes(-len(value) % 4))
            at = stop
            expected.append(text)
        out.extend(base.raw[at:])
        result = bytes(out)
        after = self.parse(result, c)
        need(
            [u.source for u in after.units] == expected
            and [u.speaker for u in after.units] == [u.speaker for u in base.units]
        )
        return result


def setup(context):
    context.register_format(Book())
