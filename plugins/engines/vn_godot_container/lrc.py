# SPDX-License-Identifier: GPL-3.0-only
"""Private editable timed words for the pinned Until Then karaoke grammar."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

CONFIG = {"variant": "until-then-lrc-seconds-millis-v1"}
FORMAT_ID = "vn_godot_container:until-then-karaoke"
STAMP = re.compile(rb"\[\d{2}:[0-5]\d\.\d{3}\]")
TOOL = re.compile(rb"\[tool:[^\[\]\r\n]+\]\Z")
INLINE_CONTROL = re.compile(r"(?:\[\d{1,4}:|<\d{1,4}:)")
MAX_BYTES = 128 * 1024
MAX_LINE = 4096
MAX_UNITS = 1024


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Lyric:
    key: str
    offset: int
    end: int


class UntilThenLRC:
    api_version = 1
    format_id = FORMAT_ID
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or dict(config) != CONFIG
                or type(config["variant"]) is not str):
            fail("config", "Select the explicitly qualified Until Then timestamp and lyric layout")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES or raw.startswith(b"\xef\xbb\xbf"):
            fail("limit", "Expected bounded native UTF-8 karaoke bytes without a BOM")
        units, spans, offset = [], [], 0
        for ordinal, line in enumerate(raw.splitlines(keepends=True)):
            if ordinal >= MAX_UNITS or len(line) > MAX_LINE:
                fail("limit", "Native karaoke file exceeds its line or unit budget")
            if line.endswith(b"\r\n"):
                body = line[:-2]
            elif line.endswith(b"\n"):
                body = line[:-1]
            else:
                body = line
            if b"\r" in body or b"\0" in body:
                fail("layout", "Unexpected control byte inside a native karaoke line")
            try:
                body.decode("utf-8", "strict")
            except UnicodeError as error:
                raise FormatError("encoding", "Karaoke lines require exact UTF-8") from error
            match = STAMP.match(body)
            if match:
                native_payload = body[match.end():]
                editable = native_payload.strip(b" \t")
                if editable:
                    key = f"line-{ordinal + 1:04d}"
                    prefix = match.end() + len(native_payload) - len(native_payload.lstrip(b" \t"))
                    source = editable.decode("utf-8")
                    if INLINE_CONTROL.search(source):
                        fail("unsupported", "Karaoke text contains another embedded timestamp")
                    units.append(Unit(key, source, order=len(units)))
                    spans.append(Lyric(key, offset + prefix, offset + prefix + len(editable)))
            elif body.strip(b" \t") and not TOOL.fullmatch(body):
                fail("layout", "Unknown native karaoke row or metadata syntax")
            offset += len(line)
        if offset != len(raw) or not units:
            fail("layout", "Native karaoke timing and editable text are incomplete")
        return Document(self.format_id, raw, tuple(units), tuple(spans))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail("snapshot", "Karaoke render needs the original document and a replacement mapping")
        baseline = self.parse(document.raw, config)
        if baseline != document or baseline.state != document.state:
            fail("snapshot", "Karaoke source document or byte positions changed")
        changes, allowed = {}, {unit.key for unit in baseline.units}
        for key, value in replacements.items():
            if type(key) is not str or key not in allowed or key in changes:
                fail("key", "Karaoke replacement refers to a duplicate or unknown lyric line")
            if (type(value) is not str or not value.strip() or value != value.strip(" \t")
                    or len(value) > MAX_LINE or INLINE_CONTROL.search(value)
                    or any(unicodedata.category(ch) in {"Cc", "Cs", "Zl", "Zp"} for ch in value)):
                fail("text", "Karaoke replacement must be one text line without timing markers")
            try:
                changes[key] = value.encode("utf-8", "strict")
            except UnicodeError as error:
                raise FormatError("encoding", "Replacement does not have exact UTF-8") from error
        if not changes:
            return baseline.raw
        output, previous = bytearray(), 0
        for span in baseline.state:
            encoded = changes.get(span.key)
            if encoded is not None:
                output.extend(baseline.raw[previous:span.offset])
                output.extend(encoded)
                previous = span.end
                if len(output) > MAX_BYTES:
                    fail("limit", "Rebuilt karaoke exceeds its native byte limit")
        output.extend(baseline.raw[previous:])
        result = bytes(output)
        fresh = self.parse(result, config)
        if tuple((unit.key, unit.source) for unit in fresh.units) != tuple(
                (unit.key, changes[unit.key].decode("utf-8") if unit.key in changes else unit.source)
                for unit in baseline.units):
            fail("verify", "Native karaoke readback changed line identity or text")
        return result
