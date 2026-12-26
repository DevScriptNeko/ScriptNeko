# SPDX-License-Identifier: GPL-3.0-only
"""Plain xAMI SCR tables with an explicit CP932 choice. No runtime or RIO.

Independent format implementation based on compile_data in mltcomp.cc
and escape_char_default in mltwrite.cc (MIT, morkt/Muv-Luv-Ru).
https://github.com/morkt/Muv-Luv-Ru/tree/a729df637ed0d69493634c093fd1d6a620cfda22/xami
"""

from collections.abc import Mapping
from hashlib import sha256
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

from . import latin


VARIANT = "amaterasu-scr-v1"
_HEADER = Struct("<4sII")
_ROW = Struct("<III")
_LIMIT = 64 * 1024**2
_LINE = 1_000_000
_CONTROLS = {
    "\n": "[n]", "\x01": "[e]", "\x02": "[l]", "\x03": "[p]",
    "\x12": "[c]", "\x13": "[d]", "\x1e": "[m]", "\x05": "[r]",
}
_DISPLAY = str.maketrans(_CONTROLS)
_NATIVE = {value: key for key, value in _CONTROLS.items()}
_TOKEN = re.compile(r"\[[nelpcdmr]\]")
_BAD = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff]")


def _display(body, mapped):
    try:
        text = body.decode("cp932")
        if text.encode("cp932") != body:
            raise FormatError("encoding", "Ambiguous SCR source byte mapping")
    except UnicodeError as error:
        raise FormatError("encoding", "Expected CP932 SCR text") from error
    if _TOKEN.search(text):
        raise FormatError("control", "Literal SCR text conflicts with visible control tokens")
    value = text.translate(_DISPLAY)
    if len(value) > _LINE or _BAD.search(value):
        raise FormatError("control", "Unsupported SCR control or excessive row length")
    return latin.restore(value) if mapped else value


def _encode(unit, text, mapped):
    if type(text) is not str or len(text) > _LINE or _BAD.search(text):
        raise FormatError("control", "Expected bounded SCR text with visible control tokens", unit.key)
    if not _TOKEN.sub("", text).strip() or _TOKEN.findall(text) != _TOKEN.findall(unit.source):
        raise FormatError("control", "Keep SCR controls in order and supply nonempty text", unit.key)
    native = _TOKEN.sub(lambda match: _NATIVE[match[0]], text)
    try:
        body = (latin.store(native) if mapped else native).encode("cp932")
    except UnicodeEncodeError as error:
        code = ord(error.object[error.start])
        raise FormatError("encoding", f"SCR cannot store U+{code:04X} in the selected CP932 mode", unit.key) from error
    except ValueError as error:
        raise FormatError("encoding", str(error), unit.key) from error
    if _display(body, mapped) != text:
        raise FormatError("encoding", "Lossy SCR character mapping", unit.key)
    return body


class ScrFormat:
    api_version = 1
    format_id = "vn_rugp:scr"
    version = "1.1.0"

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) - {"variant", "encoding", "glyph_map"}
                or config.get("variant") != VARIANT or config.get("encoding") != "cp932"
                or config.get("glyph_map", latin.GLYPH_MAP) != latin.GLYPH_MAP):
            raise FormatError("config", "Select the Amaterasu SCR variant and CP932 encoding")

    def parse(self, raw, config):
        self.validate_config(config)
        mapped = "glyph_map" in config
        if type(raw) is not bytes or not _HEADER.size <= len(raw) <= _LIMIT:
            raise FormatError("limit", "Invalid SCR file size")
        magic, table_type, count = _HEADER.unpack_from(raw)
        cursor = _HEADER.size + count * _ROW.size
        if magic != b"SCR\0" or not 1 <= count <= 100_000 or cursor > len(raw):
            raise FormatError("structure", "Invalid SCR header or row count")
        occurrences, units, rows = {}, [], []
        for offset, size, identity in _ROW.iter_unpack(memoryview(raw)[_HEADER.size:cursor]):
            end = offset + size
            # The DVD translation has repeated IDs in both types, including
            # distinct text and empty rows. Count physical occurrences, never
            # coalesce by content, and keep the original ID on the wire.
            occurrence = occurrences.get(identity, 0) + 1
            if occurrence > 1 and table_type not in (1, 2):
                raise FormatError("duplicate_key", "Duplicate SCR line ID")
            occurrences[identity] = occurrence
            if offset != cursor or end >= len(raw) or size > 2 * _LINE or raw[end]:
                raise FormatError("structure", "Invalid SCR text range or missing terminator")
            value = _display(raw[offset:end], mapped)
            key = f"scr-{identity:08x}"
            if occurrence > 1:
                key += f"-{occurrence}"
            if _TOKEN.sub("", value).strip():
                units.append(Unit(key, value, order=len(units)))
            rows.append((key, identity, offset, end))
            cursor = end + 1
        if cursor != len(raw):
            raise FormatError("structure", "Unexpected trailing SCR data")
        if not units:
            raise FormatError("source", "No translatable SCR rows")
        return Document(self.format_id, raw, tuple(units), (sha256(raw).digest(), tuple(rows), mapped))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError("snapshot", "Expected an SCR document and translations")
        fresh = self.parse(document.raw, config)
        if document != fresh or document.state != fresh.state:
            raise FormatError("snapshot", "SCR source or fields changed")
        units = {unit.key: unit for unit in fresh.units}
        edits = dict(translations)
        if edits.keys() - units.keys():
            raise FormatError("unknown_key", "Unknown or noneditable SCR line ID")
        if not edits:
            return fresh.raw
        rows = fresh.state[1]
        cursor = _HEADER.size + _ROW.size * len(rows)
        directory = bytearray(fresh.raw[:_HEADER.size])
        bodies = bytearray()
        for key, identity, start, end in rows:
            body = _encode(units[key], edits[key], fresh.state[2]) if key in edits else fresh.raw[start:end]
            directory.extend(_ROW.pack(cursor, len(body), identity))
            cursor += len(body) + 1
            if cursor > _LIMIT:
                raise FormatError("limit", "Edited SCR exceeds 64 MiB")
            bodies.extend(body)
            bodies.append(0)
        output = bytes(directory + bodies)
        check = self.parse(output, config)
        if {unit.key: unit.source for unit in check.units} != {**{k: u.source for k, u in units.items()}, **edits}:
            raise FormatError("structure", "SCR edit changed row identities or text")
        return output
