"""Plain xAMI MLT tables only. No AMI, RIO, SCR binary or game runtime.

Format references: morkt/Muv-Luv-Ru a729df637ed0d69493634c093fd1d6a620cfda22,
xami/{README.md,mltcomp.cc,mltcomp.hpp,mltwrite.cc}. Independent implementation.
The compiler selects the ru slot, falling back to en. MLT has no speaker field.
"""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import Document, FormatError, Unit


VARIANT = "xami-mlt-v1"
_LIMIT = 64 * 1024**2
_BOM = b"\xef\xbb\xbf"
_HEADER = re.compile(rb"SCR[ \t]+([0-9]{1,10})(?:[ \t]+((?i:utf-?8|shift-jis)))?\r?\n")
_ENTRY = re.compile(rb"[ \t]*\[([0-9a-fA-F]{1,8})(?:\|(jp|en|ru))?\]( ?)")
_BAD = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff]|\\(?![nelfprcdm])|//")
_ESCAPE = re.compile(r"\\[nelfprcdm]")


def _column(config):
    if (not isinstance(config, Mapping) or set(config) - {"variant", "source_language", "write_target"}
            or config.get("write_target", True) is not True
            or config.get("variant") != VARIANT or config.get("source_language") not in ("en", "ja")):
        raise FormatError("config", "Select an English or Japanese xAMI MLT source")
    return b"jp" if config["source_language"] == "ja" else b"en"


def _header(stream):
    line = stream.readline(128)
    bom = line.startswith(_BOM)
    header = _HEADER.fullmatch(line.removeprefix(_BOM))
    if not header or int(header[1]) > 0xffffffff:
        raise FormatError("structure", "Invalid MLT script header")
    label = (header[2] or b"").lower()
    if bom and label == b"shift-jis":
        raise FormatError("encoding", "MLT byte order mark conflicts with Shift-JIS")
    count = stream.readline(32)
    if not re.fullmatch(rb"[0-9]{1,10}\r?\n", count) or not 1 <= int(count) <= 100_000:
        raise FormatError("count", "Expected 1 to 100000 MLT script IDs")
    return ("utf-8" if bom or label in (b"utf8", b"utf-8") else "cp932",
            int(count), b"\r\n" if count.endswith(b"\r\n") else b"\n")


def _check(text):
    if type(text) is not str or len(text) > 1_000_000 or _BAD.search(text):
        raise FormatError("control", "Invalid MLT text, comment delimiter or escape")


def _records(raw):
    if type(raw) is not bytes or len(raw) > _LIMIT:
        raise FormatError("limit", "Expected MLT bytes up to 64 MiB")
    stream = BytesIO(raw)
    encoding, count, newline = _header(stream)
    records = {}
    for _ in range(500_000):
        start = stream.tell()
        if start == len(raw):
            break
        line = stream.readline(4_000_128)
        end = stream.tell()
        if len(line) >= 4_000_128:
            raise FormatError("limit", "MLT physical line is too long")
        eol = b"\r\n" if line.endswith(b"\r\n") else b"\n" if line.endswith(b"\n") else b""
        line = line.removesuffix(eol)
        if b"\r" in line or b"\0" in line:
            raise FormatError("structure", "Unexpected MLT binary data or bare CR")
        if not line.strip(b" \t") or line.lstrip(b" \t").startswith(b";"):
            continue
        match = _ENTRY.match(line)
        if not match:
            raise FormatError("structure", "Expected an MLT hexadecimal ID and language")
        identity = int(match[1], 16)
        lang = match[2] or b"ru"
        row = records.setdefault(identity, {})
        if len(records) > count:
            raise FormatError("count", "More MLT script IDs than declared")
        if lang in row:
            raise FormatError("duplicate_key", "Duplicate MLT ID and language")
        # A slash cannot be a trail byte in CP932. Decode before checking
        # backslashes, which CAN be trail bytes (e.g. the character 表).
        value, sep, _ = line[match.end():].partition(b"//")
        if sep:
            value = value.rstrip(b" \t")
        try:
            text = value.decode(encoding)
        except UnicodeError as exc:
            raise FormatError("encoding", "MLT row does not match the header encoding") from exc
        _check(text)
        left = start + match.end()
        row[lang] = (text, left, left + len(value), bool(match[3]), end, eol, match[1])
    if stream.tell() < len(raw):
        raise FormatError("limit", "MLT exceeds 500000 physical rows")
    if len(records) != count:
        raise FormatError("count", "MLT script ID count differs from header")
    return encoding, newline, records


class MltFormat:
    api_version = 1
    format_id = "vn_rugp:mlt"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        _column(config)

    def parse(self, raw, config):
        lang = _column(config)
        encoding, newline, records = _records(raw)
        units, slots = [], []
        for identity, row in records.items():
            source = row.get(lang)
            if not source or not source[0].strip():
                continue
            target = row.get(b"ru")
            units.append(Unit(f"mlt-{identity:08x}", source[0],
                              target=target[0] if target and target[0] else None, order=len(units)))
            if target:
                slots.append((target[1], target[2], b"" if target[3] else None, b""))
            else:
                # Insert after this source, preserving the original ID spelling,
                # line ending and the absence of a terminal newline.
                prefix = (b"" if source[5] else newline) + b"[" + source[6] + b"|ru] "
                slots.append((source[4], source[4], prefix, source[5]))
        if not units:
            raise FormatError("source", "No MLT rows in the selected source language")
        state = lang, sha256(raw).digest(), encoding, tuple(slots)
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError("snapshot", "Expected an MLT document and a translation mapping")
        fresh = self.parse(document.raw, config)
        if document != fresh or document.state != fresh.state:
            raise FormatError("snapshot", "MLT snapshot or selected language changed")
        edits = dict(translations)
        if edits.keys() - {unit.key for unit in fresh.units}:
            raise FormatError("unknown_key", "Unknown MLT script ID")
        _, _, encoding, slots = fresh.state
        size = len(fresh.raw)
        patches = []
        for unit, (start, end, prefix, suffix) in zip(fresh.units, slots, strict=True):
            if unit.key not in edits:
                continue
            value = edits[unit.key]
            _check(value)
            if value == unit.target:
                continue
            if not value.strip() or _ESCAPE.findall(value) != _ESCAPE.findall(unit.target or unit.source):
                raise FormatError("control", "Keep the MLT control sequence and nonempty text", unit.key)
            try:
                encoded = value.encode(encoding)
                if encoded.decode(encoding) != value:
                    raise FormatError("encoding", "Ambiguous MLT character mapping", unit.key)
            except UnicodeError as exc:
                raise FormatError("encoding", "Translation cannot be represented in this MLT", unit.key) from exc
            # xAMI consumes one space if present. Retain the original absence
            # of a separator unless the submitted value starts with a space.
            if prefix is None:
                prefix = b" " if encoded.startswith(b" ") else b""
            replacement = prefix + encoded + suffix
            size += len(replacement) - (end - start)
            if size > _LIMIT:
                raise FormatError("limit", "Edited MLT exceeds 64 MiB")
            patches.append((start, end, replacement))
        if not patches:
            return fresh.raw
        chunks, cursor = [], 0
        for start, end, replacement in sorted(patches):
            chunks.extend((fresh.raw[cursor:start], replacement))
            cursor = end
        chunks.append(fresh.raw[cursor:])
        output = b"".join(chunks)
        # In particular, a translation ending with '/' must never merge
        # with an adjacent comment and lose part of its text.
        check = self.parse(output, config)
        for before, after in zip(fresh.units, check.units, strict=True):
            if (before.key != after.key or before.source != after.source
                    or after.target != edits.get(before.key, before.target)):
                raise FormatError("structure", "MLT edit changed row boundaries or text", before.key)
        return output
