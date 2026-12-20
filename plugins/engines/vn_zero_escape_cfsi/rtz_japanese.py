# SPDX-License-Identifier: GPL-3.0-only
"""Staged RTZ subtitle-literal writer for fully witnessed original references."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from gzip import compress
from struct import Struct
import re
import zlib

from scriptneko.sdk import Document, Unit

from .dialogue import fail, visible
from .rtz import MAX_INFLATED, Reader, SUBTITLE_WRAPPER, instructions, literal_int

ID = "vn_zero_escape_cfsi:rtz-japanese-literals"
VARIANT = "ztd-rtz-japanese-subtitle-literal-v1"
U32 = Struct("<I")
U16 = Struct("<H")
MAX_STRING = 8192
STRING_OP = 0x0e
WIDE_STRING_OP = 0x0f
CONTROL = re.compile(r"\{[^{}\r\n]{1,128}\}")


@dataclass(frozen=True, slots=True)
class Function:
    tag: int
    arity: int
    start: int
    body: bytes


@dataclass(frozen=True, slots=True)
class Text:
    value: str
    start: int
    end: int
    number: int


def function(reader, tag=None):
    inner, arity, body = reader.function()
    if tag is not None and tag != inner:
        inner = 0
    return Function(inner, arity, reader.position - len(body), body)


def inflate(raw):
    if type(raw) is not bytes or not 16 <= len(raw) <= MAX_INFLATED or raw[4:6] != b"\x1f\x8b":
        fail("variant", "ZTD RTZ requires a bounded native gzip stream")
    expected, = U32.unpack_from(raw)
    if not 1 <= expected <= MAX_INFLATED:
        fail("bounds", "ZTD RTZ inflated size exceeds its byte budget")
    try:
        io = zlib.decompressobj(31)
        plain = io.decompress(raw[4:], expected + 1)
    except zlib.error:
        fail("variant", "ZTD RTZ gzip stream is corrupt")
    if len(plain) != expected or not io.eof or io.unused_data:
        fail("bounds", "ZTD RTZ inflated size differs from the native header")
    return plain


def split_plain(plain):
    cursor = Reader(plain)
    if cursor.number():
        fail("variant", "Unqualified ZTD RTZ header")
    for _ in range(cursor.number()):
        cursor.take(cursor.number())
    cursor.take(8 * cursor.number())
    for _ in range(cursor.number()):
        cursor.take(8 * cursor.number() + 8)
    funcs = []
    for _ in range(cursor.number()):
        tag, = U32.unpack(cursor.take(4))
        kind = cursor.byte()
        if kind not in (0, 1):
            fail("variant", "Unqualified ZTD RTZ function-table entry")
        funcs.append(function(cursor, tag) if kind else Function(0, 0, 0, b""))
    funcs.append(function(cursor))
    cursor.take(8)
    for _ in range(2):
        cursor.take(8 * cursor.number())
    tables = []
    begin = cursor.position
    for width, encoding in ((1, "utf8"), (2, "utf-16-le")):
        entries = {}
        previous = -1
        for number in range(cursor.number() if cursor.position < len(plain) else 0):
            start = cursor.position
            key, = U32.unpack(cursor.take(4))
            if key <= previous:
                fail("variant", "ZTD RTZ requires strictly sorted unique string-table keys")
            previous = key
            length = cursor.number() * width
            if length > MAX_STRING:
                fail("bounds", "ZTD RTZ literal exceeds the bounded byte limit")
            text = cursor.take(length).decode(encoding)
            entries[key] = Text(text, start, cursor.position, number)
        tables.append(entries)
    if plain[cursor.position:] not in (b"", b"\0"):
        fail("variant", "ZTD RTZ has an unqualified trailing section")
    end = max((x.end for x in tables[0].values()), default=begin)
    return tuple(funcs), tables[0], tables[1], begin, end


def witnesses(funcs):
    by_ref, selected, eligible = defaultdict(list), defaultdict(list), defaultdict(set)
    wrapper = {
        i for i, f in enumerate(funcs[:-1]) if f.tag == SUBTITLE_WRAPPER and f.arity in (4, 5)
        and f.body.startswith(bytes.fromhex("170054170154170254")) and f.body.endswith(b"\x63")
    }
    for f in funcs:
        code = instructions(f.body)
        points = []
        offset = f.start
        for ins in code:
            points.append(offset)
            offset += len(ins)
            if ins[0] == STRING_OP:
                key, = U32.unpack_from(ins, 1)
                by_ref[key].append(points[-1] + 1)
        for i, call in enumerate(code):
            if call[0] != 0x52 or call[3] not in (4, 5):
                continue
            target, = U16.unpack_from(call, 1)
            if target not in wrapper or funcs[target].arity != call[3]:
                continue
            start = i - (8 if call[3] == 4 else 10)
            if start < 0:
                continue
            identity, box1, voice, box2, actor, box3 = code[start:start + 6]
            value, recv = code[i - 2:i]
            if (box1 == box2 == box3 == b"\x54" and value[0] == STRING_OP and recv == b"\x17\x00"
                    and literal_int(identity) is not None and literal_int(identity) > 0
                    and literal_int(voice) is not None and literal_int(actor) is not None):
                key, = U32.unpack_from(value, 1)
                tag = (literal_int(identity), literal_int(actor))
                selected[key].append((points[i - 2] + 1, tag))
                eligible[key].add(points[i - 2] + 1)
    return by_ref, selected, eligible


def native_key(text):
    return ~zlib.crc32(text) & 0xffffffff


def key_locations(plain, key):
    pattern, at, out = U32.pack(key), 0, []
    while (at := plain.find(pattern, at)) >= 0:
        out.append(at)
        at += 1
    return out


def parse_case(raw, witness_finder=None):
    plain = inflate(raw)
    try:
        funcs, utf8, wide, begin, end = split_plain(plain)
    except (UnicodeError, ValueError):
        fail("variant", "Cannot parse the qualified ZTD RTZ frame")
    refs, calls, eligible = (witness_finder or witnesses)(funcs)
    selected, units = [], []
    for key, meanings in sorted(calls.items(), key=lambda x: min(v[0] for v in x[1])):
        literal = utf8.get(key)
        if (literal is None or not visible(literal.value) or key in wide
                or key != native_key(literal.value.encode("utf8"))):
            continue
        if set(refs[key]) != eligible[key] or sorted([literal.start,*refs[key]]) != key_locations(plain,key):
            continue
        slot = min(loc for loc,_ in meanings)
        units.append(Unit(f"literal-{slot}", literal.value, order=len(units)))
        selected.append((key, tuple(refs[key])))
    return plain, utf8, wide, begin, end, tuple(units), tuple(selected)


def byte_count(number):
    return bytes([number]) if number < 252 else b"\xfc" + U16.pack(number)


class ZtdRtzJapaneseLiterals:
    api_version = 1
    format_id = ID
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select exact ZTD literal-backed Japanese RTZ subtitles")

    def parse_native(self, raw):
        return parse_case(raw)

    def parse(self, raw, config):
        self.validate_config(config)
        _, _, _, _, _, units, origins = self.parse_native(raw)
        return Document(ID, raw, units, origins)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail("contract", "Expected original RTZ document and translation mapping")
        self.validate_config(config)
        plain, utf8, wide, begin, end, units, origins = self.parse_native(document.raw)
        if (document.format_id != ID or document.units != units or document.state != origins
                or set(translations) - {u.key for u in units}):
            fail("snapshot", "RTZ replacements differ from their original projection")
        updated = {}
        for unit, (key, targets) in zip(units, origins, strict=True):
            value = translations.get(unit.key, unit.source)
            if value == unit.source:
                continue
            if (type(value) is not str or not visible(value) or CONTROL.findall(value) != CONTROL.findall(unit.source)
                    or any(c in CONTROL.sub("", value) for c in "{}")):
                fail("literal", "ZTD RTZ edit must preserve native inline controls")
            try:
                data = value.encode("utf8")
            except UnicodeError:
                fail("encoding", "ZTD RTZ edit requires valid UTF-8")
            if len(data) > MAX_STRING:
                fail("bounds", "ZTD RTZ edit exceeds the native string budget")
            new_key = native_key(data)
            if (new_key in utf8 or new_key in wide or any(new_key == v[0] for v in updated.values())
                    or key_locations(plain, new_key)):
                fail("collision", "ZTD RTZ edit collides with an existing native key")
            updated[key] = new_key, data, targets
        if not updated:
            return document.raw
        prefix = bytearray(plain[:begin])
        records = {}
        for key, text in utf8.items():
            if key not in updated:
                records[key] = plain[text.start:text.end]
                continue
            new_key, data, positions = updated[key]
            for position in positions:
                U32.pack_into(prefix, position, new_key)
            records[new_key] = U32.pack(new_key) + byte_count(len(data)) + data
        rebuilt = bytes(prefix) + byte_count(len(records)) + b"".join(records[k] for k in sorted(records)) + plain[end:]
        if len(rebuilt) > MAX_INFLATED:
            fail("bounds", "Rebuilt ZTD RTZ exceeds its native size limit")
        raw = U32.pack(len(rebuilt)) + compress(rebuilt, mtime=0)
        result = self.parse(raw, config)
        if tuple((u.key,u.source) for u in result.units) != tuple(
                (u.key,translations.get(u.key,u.source)) for u in units):
            fail("projection", "ZTD RTZ edit changed subtitle scope or introduced a key collision")
        return raw


