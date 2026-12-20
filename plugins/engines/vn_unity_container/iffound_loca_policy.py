"""Bounded English LocaData policy; game code is never executed."""
from dataclasses import dataclass
import struct
import re
import unicodedata

MAX_BYTES = 4 * 1024 * 1024
MAX_ITEMS = 10000
PLAIN = " .,!?;:'\"()\u2018\u2019\u201c\u201d\u2013\u2014\u2026-"


def plain(value):
    return (type(value) is str and bool(value) and value == value.strip()
            and all(c in PLAIN or unicodedata.category(c)[0] in ("L", "M", "N") for c in value))


def parts(value):
    """Expose only a plain core while retaining exact native edge whitespace."""
    if type(value) is not str:
        return None
    core = value.strip()
    if not plain(core):
        return None
    first = len(value) - len(value.lstrip())
    last = len(value.rstrip())
    return value[:first], core, value[last:]


def analyze(value):
    """Admit all-plain rows; keep exact whitespace and newline boundaries."""
    single = parts(value)
    if single is not None:
        return ("single", ((single[0], single[1], single[2], ""),))
    if type(value) is not str or not ("\r" in value or "\n" in value):
        return None
    tokens = re.split(r"(\r\n|\r|\n)", value)
    lines = []
    for i in range(0, len(tokens), 2):
        body = tokens[i]
        ending = tokens[i + 1] if i + 1 < len(tokens) else ""
        part = parts(body)
        if part is None:
            if body.strip():
                return None
            lines.append((body, None, "", ending))
        else:
            lines.append((part[0], part[1], part[2], ending))
    if not any(line[1] is not None for line in lines):
        return None
    return ("multi", tuple(lines))


def replace_segments(value, changes):
    layout = analyze(value)
    if layout is None or type(changes) is not dict:
        raise ValueError("unsupported row")
    kind, lines = layout
    if any(type(i) is not int or not 0 <= i < len(lines) or lines[i][1] is None or not plain(text)
           for i, text in changes.items()):
        raise ValueError("invalid line edit")
    result = "".join(prefix + changes.get(i, core if core is not None else "") + suffix + end
                     for i, (prefix, core, suffix, end) in enumerate(lines))
    after = analyze(result)
    if after is None or after[0] != kind or len(after[1]) != len(lines):
        raise ValueError("line structure changed")
    for old, new in zip(lines, after[1], strict=True):
        if (old[0], old[2], old[3], old[1] is None) != (new[0], new[2], new[3], new[1] is None):
            raise ValueError("protected line boundary changed")
    return result


def same_boundaries(first, second):
    left, right = analyze(first), analyze(second)
    if left is None or right is None or left[0] != right[0] or len(left[1]) != len(right[1]):
        return False
    return all((a[0], a[2], a[3], a[1] is None) == (b[0], b[2], b[3], b[1] is None)
               for a, b in zip(left[1], right[1], strict=True))


@dataclass(frozen=True)
class Row:
    text: str
    begin: int
    end: int


@dataclass(frozen=True)
class Object:
    raw: bytes
    rows: tuple


def parse(raw, *, locale="en"):
    if type(raw) is not bytes or not 36 <= len(raw) <= MAX_BYTES:
        raise ValueError("invalid object budget")
    pos = 28
    def text():
        nonlocal pos
        start = pos
        if pos + 4 > len(raw):
            raise ValueError("truncated string length")
        size = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        if size < 0 or size > len(raw) - pos:
            raise ValueError("bad string length")
        try:
            value = raw[pos:pos + size].decode("utf8", "strict")
        except UnicodeError as error:
            raise ValueError("not UTF-8") from error
        pos = (pos + size + 3) & ~3
        if pos > len(raw):
            raise ValueError("bad string alignment")
        return value, start, pos
    if text()[0] != locale:
        raise ValueError("LocaData locale does not match the selected native slot")
    if pos + 4 > len(raw):
        raise ValueError("missing count")
    count = struct.unpack_from("<i", raw, pos)[0]
    pos += 4
    if not 0 <= count <= MAX_ITEMS:
        raise ValueError("bad row count")
    rows = []
    for _ in range(count):
        value, start, end = text()
        rows.append(Row(value, start, end))
    if pos != len(raw):
        raise ValueError("unsupported object tail")
    return Object(raw, tuple(rows))


def render(snapshot, edits):
    if type(snapshot) is not Object or parse(snapshot.raw) != snapshot or type(edits) is not dict:
        raise ValueError("invalid snapshot")
    captured = dict(edits)
    if captured != edits or any(type(index) is not int or not 0 <= index < len(snapshot.rows)
                                or not same_boundaries(snapshot.rows[index].text, value)
                                for index, value in captured.items()):
        raise ValueError("unsupported edit")
    if not captured:
        return snapshot.raw
    chunks = []
    previous = 0
    for index, row in enumerate(snapshot.rows):
        if index not in captured:
            continue
        chunks.append(snapshot.raw[previous:row.begin])
        encoded = captured[index].encode("utf8")
        chunks.append(struct.pack("<i", len(encoded)) + encoded + b"\0" * (-len(encoded) % 4))
        previous = row.end
    chunks.append(snapshot.raw[previous:])
    output = b"".join(chunks)
    if len(output) > MAX_BYTES:
        raise ValueError("rendered object exceeds budget")
    checked = parse(output)
    if len(checked.rows) != len(snapshot.rows) or any(after.text != captured.get(i, before.text)
            for i, (before, after) in enumerate(zip(snapshot.rows, checked.rows, strict=True))):
        raise ValueError("render integrity mismatch")
    return output
