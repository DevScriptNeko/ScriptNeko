# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Godot 4.1 OptimizedTranslation adapter for the exact Until Then lookup layout."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
from struct import pack, pack_into, unpack_from

from scriptneko.sdk import Document, FormatError, Unit
from .smaz_wire_dictionary import SYMBOLS
from .until_then_translation_keys import FIL_EMPTY_FORMAT_SHA256, LOOKUP_SHA256


VARIANT = "until-then-godot41-optimized-translation-v1"
LOCALES = {"de": "de", "en": None, "es": "es", "fil": "fil",
           "fr": "fr", "it": "it", "ja": "ja", "zh-CN": "zh_CN"}
LIMIT = 1024 * 1024
MAX_VALUE = 64 * 1024
RESOURCE_TYPE = "OptimizedTranslation"
NIL, STRING, BYTE_ARRAY, INT_ARRAY, STRING_NAME = 1, 5, 31, 32, 44
CONTROL = re.compile(r"%[sd]|\{[A-Za-z_][A-Za-z_0-9]*\}|\n")
UNQUALIFIED = re.compile(r"[%{}\[\]<>\\\x00-\x1f\x7f]")


def check(test, code, message):
    if not test:
        raise FormatError(code, message)


class Reader:
    def __init__(self, raw):
        self.raw = raw
        self.at = 0

    def take(self, size):
        check(0 <= size <= len(self.raw) - self.at, "truncated", "The translation resource is truncated")
        start = self.at
        self.at += size
        return self.raw[start:self.at]

    def uint(self, size=4):
        return int.from_bytes(self.take(size), "little")

    def text(self):
        size = self.uint()
        check(0 < size <= 1024, "limit", "The resource metadata string exceeds its bound")
        raw = self.take(size)
        check(raw.endswith(b"\0") and b"\0" not in raw[:-1], "terminator", "Invalid metadata string terminator")
        return utf8(raw[:-1])

    def view(self, kind):
        start = self.at
        if kind == INT_ARRAY:
            count = self.uint()
            check(0 < count <= 10000, "limit", "A lookup array exceeds its bound")
            self.take(count * 4)
        elif kind == BYTE_ARRAY:
            count = self.uint()
            check(0 < count < LIMIT, "limit", "The native string array exceeds its bound")
            self.take(count)
            check(not any(self.take(-count % 4)), "layout", "Nonzero native string-array padding")
        elif kind in (STRING, STRING_NAME):
            self.text()
        else:
            check(kind == NIL, "layout", "Unqualified native property type")
        return start, self.at


def utf8(raw):
    try:
        return raw.decode("utf-8", "strict")
    except UnicodeDecodeError as error:
        raise FormatError("encoding", "Expected valid UTF-8 in the translation resource") from error


@dataclass(frozen=True, slots=True)
class Row:
    identity: tuple[int, int, int]
    offset: int
    stored: int
    decoded: int
    descriptor: int

    @property
    def key(self):
        return "%04x-%08x-%08x" % self.identity


@dataclass(frozen=True, slots=True)
class Native:
    rows: tuple[Row, ...]
    payload: bytes
    payload_start: int
    payload_end: int


def int_array(raw, span):
    start, stop = span
    count = (stop - start - 4) // 4
    return unpack_from(f"<{count}I", raw, start + 4)


def structure(raw, locale):
    check(type(raw) is bytes and 64 < len(raw) < LIMIT, "limit", "Expected a bounded native translation resource")
    r = Reader(raw)
    check(r.take(4) == b"RSRC" and tuple(r.uint() for _ in range(5)) == (0, 0, 4, 1, 5),
          "variant", "Expected this little-endian Godot 4.1 binary resource")
    check(r.text() == RESOURCE_TYPE and r.uint(8) == 0 and r.uint() == 3,
          "variant", "Expected native OptimizedTranslation with its existing UID framing")
    r.uint(8)
    check(not any(r.take(44)), "layout", "Unexpected reserved resource header bytes")
    count = r.uint()
    check(1 <= count <= 16, "limit", "Invalid property name table count")
    names = tuple(r.text() for _ in range(count))
    check(len(names) == len(set(names)), "layout", "Duplicate property names")
    check(r.uint() == 0 and r.uint() == 1 and r.text().startswith("local://"),
          "layout", "Expected exactly one internal resource and no external resources")
    check(r.uint(8) == r.at and r.text() == RESOURCE_TYPE, "layout", "Internal resource position differs")
    wanted = {"hash_table": INT_ARRAY, "bucket_table": INT_ARRAY, "strings": BYTE_ARRAY, "script": NIL}
    if locale is not None:
        wanted["locale"] = STRING
    count = r.uint()
    check(count == len(wanted), "locale", "Translation resource property count differs from the selected locale")
    props = {}
    for _ in range(count):
        index, kind = r.uint(), r.uint()
        check(index < len(names), "layout", "Property name reference is out of bounds")
        name = names[index]
        check(name not in props and wanted.get(name) == kind, "layout", "Property name or type is unqualified")
        props[name] = r.view(kind)
    check(r.take(4) == b"RSRC" and r.at == len(raw), "layout", "Unexpected resource trailer")
    if locale is not None:
        reader = Reader(raw)
        reader.at = props["locale"][0]
        check(reader.text() == locale, "locale", "Native translation locale does not match the profile")
    table = int_array(raw, props["hash_table"])
    buckets = int_array(raw, props["bucket_table"])
    start, stop = props["strings"]
    count, = unpack_from("<I", raw, start)
    payload = raw[start+4:start+4+count]
    seen, rows = set(), {}
    for slot, pointer in enumerate(table):
        if pointer == 0xffffffff:
            continue
        check(pointer < len(buckets) - 1, "lookup", "Invalid native bucket pointer")
        members, seed = buckets[pointer:pointer+2]
        end = pointer + 2 + members * 4
        check(0 < members <= 64 and 0 < seed < 0xffffffff and end <= len(buckets),
              "lookup", "Invalid native bucket shape")
        used = set(range(pointer, end))
        check(not seen & used, "lookup", "Overlapping native lookup buckets")
        seen.update(used)
        for index in range(pointer+2, end, 4):
            code, offset, stored, decoded = buckets[index:index+4]
            identity = (slot, seed, code)
            descriptor = props["bucket_table"][0] + 4 + (index+1)*4
            check(0 < stored <= decoded <= MAX_VALUE and offset + stored <= len(payload)
                  and identity not in rows and descriptor + 12 <= start, "lookup", "Invalid native string reference")
            rows[identity] = Row(identity, offset, stored, decoded, descriptor)
    check(len(seen) == len(buckets) and len(rows) == 692, "lookup", "Unexpected native lookup coverage")
    first, last = props["hash_table"]
    pin = sha256(raw[first:last] + b"".join(pack("<3I", *key) for key in rows)).hexdigest()
    check(pin == LOOKUP_SHA256, "lookup", "The immutable lookup layout differs from the qualified source")
    return Native(tuple(rows.values()), payload, start, stop)


def expand(data, symbols, size):
    cursor, result = 0, bytearray()
    while cursor < len(data):
        token = data[cursor]
        cursor += 1
        if token < 254:
            emit = symbols[token]
        else:
            count = 1
            if token == 255:
                check(cursor < len(data), "compression", "Truncated Smaz literal run")
                count = data[cursor] + 1
                cursor += 1
            check(count <= len(data) - cursor, "compression", "Truncated Smaz literal")
            emit = data[cursor:cursor + count]
            cursor += count
        check(len(result) + len(emit) <= size, "compression", "Smaz output exceeds its declared length")
        result.extend(emit)
    check(len(result) == size, "compression", "Smaz output differs from its declared length")
    return bytes(result)


def controls(value):
    check(not UNQUALIFIED.search(CONTROL.sub("", value)), "control", "Unqualified text control syntax")
    return tuple(CONTROL.findall(value))


def controls_hash(markers):
    return sha256(json.dumps(markers, separators=(",", ":")).encode("utf-8")).hexdigest()


def append_values(raw, native, updates):
    prefix = bytearray(raw[:native.payload_start])
    payload = bytearray(native.payload)
    suffix = raw[native.payload_end:]
    for row in native.rows:
        target = updates.get(row.key)
        if target is not None:
            data = target.encode("utf-8") + b"\0"
            check(len(prefix) + 4 + len(payload) + len(data) + len(suffix) + 3 < LIMIT,
                  "limit", "The compiled translation exceeds its resource byte limit")
            pack_into("<3I", prefix, row.descriptor, len(payload), len(data), len(data))
            payload.extend(data)
    return bytes(prefix) + pack("<I", len(payload)) + payload + bytes(-len(payload) % 4) + suffix


class UntilThenOptimizedTranslation:
    api_version = 1
    format_id = "vn_godot_container:until-then-optimized-translation"
    version = "1.0.0"
    can_write = True

    def __init__(self, checkpoint=None):
        self.checkpoint = checkpoint

    @staticmethod
    def validate_config(config):
        check(isinstance(config, Mapping) and set(config) == {"variant", "source_locale"}
              and config["variant"] == VARIANT and type(config["source_locale"]) is str
              and config["source_locale"] in LOCALES, "config", "Select the pinned source locale and native format")

    def capture(self, raw, config):
        self.validate_config(config)
        locale = config["source_locale"]
        native = structure(raw, LOCALES[locale])
        units = []
        for index, row in enumerate(native.rows):
            if self.checkpoint is not None and index % 64 == 0:
                self.checkpoint()
            body = native.payload[row.offset:row.offset + row.stored]
            if row.stored != row.decoded:
                body = expand(body, SYMBOLS, row.decoded)
            check(body.endswith(b"\0") and b"\0" not in body[:-1], "terminator", "Invalid native value terminator")
            value = utf8(body[:-1])
            controls(value)
            units.append(Unit(row.key, value, order=index))
        return native, Document(self.format_id, raw, tuple(units), (locale, sha256(raw).hexdigest()))

    def parse(self, raw, config):
        return self.capture(raw, config)[1]

    def render(self, document, translations, config):
        check(type(document) is Document, "snapshot", "Expected the original translation document")
        native, before = self.capture(document.raw, config)
        check(isinstance(translations, Mapping) and len(translations) <= len(before.units),
              "mapping", "Expected a bounded translation mapping")
        declared = len(translations)
        known = {unit.key: unit.source for unit in before.units}
        targets = {}
        fallback = FIL_EMPTY_FORMAT_SHA256 if before.state[0] == "fil" else {}
        for key, value in translations.items():
            check(type(key) is str and key in known and key not in targets and len(targets) < declared,
                  "mapping", "Replacement key is invalid or duplicated")
            check(type(value) is str, "mapping", "Replacement values must be strings")
            old = known[key]
            if value != old:
                check(value.strip(), "clear_unsupported", "Clearing a translated value changes native language fallback")
                try:
                    byte_count = len(value.encode("utf-8"))
                except UnicodeEncodeError as error:
                    raise FormatError("encoding", "Edited translation requires valid Unicode", key) from error
                check(byte_count + 1 <= MAX_VALUE, "limit", "A replacement exceeds its native UTF-8 byte limit")
                markers = controls(value)
                if not old and key in fallback:
                    check(controls_hash(markers) == fallback[key], "control", "An empty value must preserve English fallback controls")
                else:
                    check(markers == controls(old), "control", "A replacement must preserve ordered controls")
            targets[key] = value
        check(len(targets) == declared and len(translations) == declared, "mapping", "Replacement mapping changed")
        check(document == before and type(document.state) is tuple and document.state == before.state,
              "snapshot", "The original translation snapshot has changed")
        changes = {key: value for key, value in targets.items() if value != known[key]}
        if not changes:
            return before.raw
        output = append_values(before.raw, native, changes)
        fresh, result = self.capture(output, config)
        check(fresh.payload.startswith(native.payload) and all(
            row == new or row.key in changes for row, new in zip(native.rows, fresh.rows, strict=True)),
            "verification", "Non-target native values or string storage changed")
        check(result.units == tuple(replace(unit, source=changes.get(unit.key, unit.source)) for unit in before.units),
              "verification", "Fresh native lookup differs from the requested replacements")
        return output
