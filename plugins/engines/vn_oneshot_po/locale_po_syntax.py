# SPDX-License-Identifier: GPL-3.0-only
"""Literal scanner for the specific desktop OneShot PO delivery dialect."""

from dataclasses import dataclass, field
from hashlib import sha256
from zlib import crc32

from . import complete_text as text

JA_DUPLICATE_SOURCE = "74a883a037bc227f91891ab654a753d3a99f31ab06ae5b5d2b6e594a692b41f8"
ZH_UNADMITTED_TARGETS = {
    "7500a48fa98468a69c6eb34016613b87b7236103b1d29ce0c6f0de8a5074ab3f",
    "3e8c31bccd81ce752591b1faac32bc8793934edc366617d2ae4b57712b960f38",
    "71d5dee1ae0719cbb42c12f7e0f612c5cfe8c1b22e92c9900ac335569143173f",
}


@dataclass
class Literal:
    parts: list[str] = field(default_factory=list)
    start: int | None = None
    end: int | None = None
    opaque: bool = False

    def append(self, value, begin, end, allow_pinned_zh_literals):
        try:
            self.parts.append(text.native_literal(value))
        except text.FormatError:
            if (
                not allow_pinned_zh_literals
                or sha256(b"msgstr " + value).hexdigest() not in ZH_UNADMITTED_TARGETS
            ):
                raise
            self.opaque = True
        if self.start is None:
            self.start = begin
        self.end = end


def parse_po(raw, locale):
    if (
        type(raw) is not bytes
        or len(raw) > text.LIMIT
        or b"\r" in raw.replace(b"\r\n", b"")
    ):
        text.fail("po", "Invalid bounded native OneShot PO document")
    try:
        raw.decode("utf8", "strict")
    except UnicodeError as error:
        raise text.FormatError("po", "Native OneShot PO source is not UTF-8") from error

    result, offset = {}, 0
    source, target, current = None, None, None
    referenced, row_referenced = False, False

    def commit():
        if source is None:
            return
        key = "".join(source.parts)
        if not key and target is None:
            return
        if target is None:
            text.fail("po", "Native OneShot PO row lacks its translation field")
        item = crc32(key.encode("utf8"))
        value = "".join(target.parts)
        if len(key) > text.FIELD or len(value) > text.FIELD or len(result) >= text.ROWS:
            text.fail("po", "Native OneShot PO field or row bound exceeded")
        if item in result:
            indexed = result[item]
            if (
                locale != "ja"
                or key != indexed.source
                or sha256(key.encode("utf8")).hexdigest() != JA_DUPLICATE_SOURCE
            ):
                text.fail("po", "Unqualified native OneShot duplicate or CRC collision")
            # The installed loader's later assignment wins. Leave its first copy untouched.
            del result[item]
        result[item] = text.PoRow(
            key,
            None if target.opaque else value,
            row_referenced,
            (target.start, target.end),
        )

    for physical in raw.splitlines(keepends=True):
        line = physical.rstrip(b"\r\n")
        if len(line) > text.FIELD * 12 + 8:
            text.fail("po", "Native OneShot PO line exceeds its bound")
        if offset == 0 and line.startswith(b"\xef\xbb\xbf#"):
            line = line[3:]
        if line.startswith(b"msgid "):
            if source is not None:
                text.fail("po", "Native OneShot PO row lacks its separator")
            current = source = Literal()
            row_referenced, referenced = referenced, False
            indent = 6
        elif line.startswith(b"msgstr "):
            if source is None or target is not None:
                text.fail("po", "Native OneShot PO target is orphaned or duplicated")
            current = target = Literal()
            indent = 7
        elif line.startswith(b'"') and current is not None:
            indent = 0
        elif not line or line.startswith(b"#"):
            commit()
            source, target, current = None, None, None
            if line.startswith(b"#: "):
                referenced = True
            offset += len(physical)
            continue
        else:
            text.fail("po", "Unqualified native OneShot PO syntax")
        literal = line[indent:].rstrip(b" \t")
        current.append(
            literal,
            offset + indent,
            offset + indent + len(literal),
            locale == "zh-Hans" and indent == 7,
        )
        offset += len(physical)
    commit()
    return result
