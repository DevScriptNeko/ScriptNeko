"""DataBaseParam index 1 system strings, v4 Black Butterfly and v7 Ashen Hawk."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from struct import unpack_from, pack_into
import re

from scriptneko.sdk import Document, FormatError, Unit

CONTROL = re.compile(r"\\[^\r\n]?")


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Layout:
    version: int
    table_start: int
    table_end: int
    next_start: int
    pointers: tuple[tuple[int, int, str], ...]
    blocks: tuple[tuple[int, int, int], ...]


def layout(raw: bytes, version: int) -> Layout:
    if type(raw) is not bytes or not 16 < len(raw) <= 2 * 1024 * 1024:
        fail("limit", "Database source size outside witnessed bound")
    header = 14 if version == 4 else 60
    if raw[:4] != b"STSC" or unpack_from("<I", raw, 4)[0] != header or unpack_from("<I", raw, 8)[0] != version:
        fail("variant", "Expected installed STSC database header")
    count = 6 if version == 4 else 11
    blocks = []
    for i in range(count):
        position = header + i * 10
        if raw[position] != 0x20:
            fail("variant", "Expected DataBaseParam table")
        index = raw[position + 1]
        start, end = unpack_from("<II", raw, position + 2)
        if not header + count * 10 <= start <= end <= len(raw):
            fail("bounds", "Invalid database block")
        blocks.append((index, start, end))
    if (blocks[0][0] != 1 or blocks[0][1] != header + count * 10 + 2
            or raw[header + count * 10:header + count * 10 + 2] != b"\x01\x00"
            or (blocks[0][2] - blocks[0][1]) % 8):
        fail("variant", "Expected first system-text pointer table")
    start, end = blocks[0][1:]
    next_start = blocks[1][1]
    if not end <= next_start:
        fail("bounds", "System-text string pool overlaps next block")
    pointers = []
    for i in range((end - start) // 8):
        slot = start + i * 8
        pointer, reserved = unpack_from("<II", raw, slot)
        if reserved != 0:
            fail("variant", "Unexpected system-text record second field")
        if pointer == 0:
            continue
        if not (end <= pointer < len(raw)):
            fail("bounds", "System-text pointer outside source")
        stop = raw.find(b"\0", pointer, min(len(raw), pointer + 16385))
        if stop < 0:
            fail("bounds", "Unterminated system text")
        try:
            value = raw[pointer:stop].decode("utf8")
        except UnicodeError as error:
            raise FormatError("encoding", "Invalid UTF-8 system text") from error
        if value:
            pointers.append((slot, pointer, value))
    return Layout(version, start, end, next_start, tuple(pointers), tuple(blocks))


class SystemText:
    api_version = 1
    version = "1.0.0"

    def __init__(self, engine_version: int):
        self.engine_version = engine_version
        self.format_id = f"vn_psychedelica_database:system-text-v{engine_version}"
        self.config = {"variant": f"psychedelica-database-v{engine_version}-system-text-v1"}

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            fail("config", "Select installed database system-text variant")

    def parse(self, raw, config):
        self.validate_config(config)
        state = layout(raw, self.engine_version)
        units = tuple(Unit(f"system-{slot:08x}", value, order=i)
                      for i, (slot, _, value) in enumerate(state.pointers))
        return Document(self.format_id, raw, units, state)

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(replacements, Mapping):
            fail("contract", "Expected database source snapshot and replacement map")
        baseline = self.parse(document.raw, config)
        if document != baseline:
            fail("snapshot", "Database source snapshot differs")
        if set(replacements) - {x.key for x in baseline.units}:
            fail("key", "Unknown database unit")
        output = bytearray(document.raw)
        for unit, (slot, _, source) in zip(baseline.units, baseline.state.pointers):
            target = replacements.get(unit.key, source)
            if target == source:
                continue
            if type(target) is not str or not target or len(target) > 16384 or CONTROL.findall(target) != CONTROL.findall(source):
                fail("literal", "Changed system text must preserve controls")
            encoded = target.encode("utf8")
            pack_into("<I", output, slot, len(output))
            output.extend(encoded + b"\0")
        if len(output) == len(document.raw):
            return document.raw
        output.extend(b"\0" * ((-len(output)) & 15))
        result = bytes(output)
        fresh = self.parse(result, config)
        expected = [(u.key, replacements.get(u.key, u.source)) for u in baseline.units]
        if [(u.key, u.source) for u in fresh.units] != expected:
            fail("verify", "Fresh system-text readback differs")
        return result
