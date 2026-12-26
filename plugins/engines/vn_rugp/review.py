"""Local AgeReVerse review CSV only. No game archive or runtime access.

Format facts: RepressedAlliance/AgeReVerse a632c8ede6a54991fa34ed200a1cf19d206a36bc,
rUGP/docs/chapter-texts.md and rUGP/tools/text/{local_chapter_review,chapter_review}.py.
"""

from collections.abc import Mapping
from hashlib import sha256
import json
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit


VARIANT = "agereverse-local-chapter-review-v1"
_HEADER = (
    "binding_id", "jp_text", "en_text", "translated_text", "cn_annotations",
    "kind", "review_scope", "jp_utf8_sha256", "en_utf8_sha256", "base_edit_sha256",
)
_LIMIT = 64 * 1024**2
_HASH = re.compile("[0-9a-f]{64}")
_SPECIAL = re.compile(rb'[,"\r\n]')
_TOKEN = re.compile(r"<(?:([0-9A-F]{2,6})>)?")
_NAME = re.compile(r"【([^【】]*)】")


def _column(config):
    if (not isinstance(config, Mapping) or set(config) != {"variant", "source_language"}
            or config["variant"] != VARIANT or config["source_language"] not in ("ja", "en")):
        raise FormatError("config", "Select an English or Japanese local review source")
    return 1 if config["source_language"] == "ja" else 2


def _records(raw):
    """Strict ten-cell CSV with byte offsets for the single writable cell."""
    cursor = 3 if raw.startswith(b"\xef\xbb\xbf") else 0
    while cursor < len(raw):
        cells = []
        for column in range(len(_HEADER)):
            start = cursor
            if raw.startswith(b'"', start):
                cursor += 1
                while True:
                    closing = raw.find(b'"', cursor)
                    if closing < 0:
                        raise FormatError("structure", "Unterminated review field")
                    cursor = closing + 1
                    if not raw.startswith(b'"', cursor):
                        break
                    cursor += 1
                value = raw[start + 1:closing].replace(b'""', b'"')
            else:
                marker = _SPECIAL.search(raw, start)
                cursor = marker.start() if marker else len(raw)
                value = raw[start:cursor]
            if column == 3:
                target_span = start, cursor
            try:
                cells.append(value.decode("utf-8"))
            except UnicodeError as exc:
                raise FormatError("encoding", "Review tables require UTF-8") from exc
            if column < len(_HEADER) - 1:
                if not raw.startswith(b",", cursor):
                    raise FormatError("structure", "Expected ten local review columns")
                cursor += 1
        if raw.startswith(b"\r\n", cursor):
            cursor += 2
        elif raw.startswith(b"\n", cursor):
            cursor += 1
        elif cursor != len(raw):
            raise FormatError("structure", "Unexpected data after review row")
        yield tuple(cells), target_span


def _decode(value):
    """Preserve the visible editor notation. Decode exactly once for checks."""
    if not isinstance(value, str) or len(value) > 1_000_000:
        raise FormatError("limit", "Expected at most one million characters in a review field")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value):
        raise FormatError("control", "Write control characters using uppercase hexadecimal tokens")

    def control(match):
        code = int(match[1], 16) if match[1] else -1
        if 0 <= code <= 0x10FFFF and match[1] == f"{code:02X}":
            char = chr(code)
            if char == "<" or unicodedata.category(char) in ("Cc", "Cf"):
                return char
        raise FormatError("control", "Invalid control token. Use <3C> for a literal less-than sign")

    return _TOKEN.sub(control, value)


def _validate_target(value, kind):
    decoded = _decode(value)
    if kind != "cstring" and "\x03" in decoded:
        raise FormatError("control", "Only cstring targets allow <03>")
    if "\u2060" in decoded:
        # Bound each scan at the next closing bracket, including malformed
        # nested labels. A joiner outside a label is valid in a translation.
        for segment in decoded.split("】")[:-1]:
            if "\u2060" in segment.partition("【")[2]:
                raise FormatError("control", "Speaker names cannot contain <2060>")


def _validate(row):
    if not row[0].strip() or any(unicodedata.category(c) == "Cc" for c in row[0]):
        raise FormatError("key", "Invalid review binding")
    if row[5] not in ("cvm", "cstring", "recovered_message"):
        raise FormatError("structure", "Unsupported review row kind")
    # This is the external baseline's revision token. It must survive edits,
    # including when opening a previously edited local review.
    if not _HASH.fullmatch(row[9]):
        raise FormatError("structure", "Invalid review baseline digest")
    if len(row[4]) > 1_000_000:
        raise FormatError("limit", "Oversized review annotation list")
    for column in (1, 2):
        decoded = _decode(row[column])
        expected = row[column + 6]
        if expected:
            if sha256(decoded.encode("utf-8")).hexdigest() != expected:
                raise FormatError("source", "Review source text or controls do not match their digest")
        elif decoded:
            raise FormatError("source", "Missing digest for a populated review source")
    _validate_target(row[3], row[5])
    try:
        notes = json.loads(row[4])
    except (ValueError, RecursionError) as exc:
        raise FormatError("structure", "Invalid review annotations") from exc
    if not isinstance(notes, list) or not all(isinstance(item, str) for item in notes):
        raise FormatError("structure", "Review annotations must be a JSON string list")


class ChapterReviewFormat:
    api_version = 1
    format_id = "vn_rugp:review"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        _column(config)

    def parse(self, raw, config):
        column = _column(config)
        if type(raw) is not bytes or len(raw) > _LIMIT or b"\0" in raw:
            raise FormatError("structure", "Expected a plain review table up to 64 MiB")
        rows = _records(raw)
        if next(rows, ((),))[0] != _HEADER:
            raise FormatError("structure", "Expected the local ten-column chapter review header")
        units, spans, seen = [], [], set()
        for row, span in rows:
            if len(seen) >= 100_000:
                raise FormatError("limit", "Review exceeds 100000 rows")
            _validate(row)
            if row[0] in seen:
                raise FormatError("duplicate_key", "Duplicate review binding")
            seen.add(row[0])
            if not row[column + 6]:
                continue  # Absent slot. A hashed empty string is a real slot.
            source = row[column]
            label = _NAME.match(source)
            speaker = label[1] if label and label[1].strip() and "<" not in label[1] else None
            units.append(Unit(row[0], source, target=row[3], speaker=speaker, order=len(units)))
            spans.append((*span, row[5]))
        if not units:
            raise FormatError("source", "No source slots for the selected review language")
        state = (column, sha256(raw).digest(), tuple(spans))
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError("snapshot", "Expected a review snapshot and translation mapping")
        fresh = self.parse(document.raw, config)
        if document != fresh or document.state != fresh.state:
            raise FormatError("snapshot", "Review document or source language changed")
        edits = dict(translations)
        if edits.keys() - {unit.key for unit in fresh.units}:
            raise FormatError("unknown_key", "Unknown or unavailable review binding")
        parts, cursor, size = [], 0, len(fresh.raw)
        for unit, (start, end, kind) in zip(fresh.units, fresh.state[2], strict=True):
            value = edits.get(unit.key, unit.target)
            if value == unit.target:
                continue
            _validate_target(value, kind)
            cell = value.encode("utf-8")
            if b',' in cell or b'"' in cell or fresh.raw.startswith(b'"', start):
                cell = b'"' + cell.replace(b'"', b'""') + b'"'
            size += len(cell) - (end - start)
            if size > _LIMIT:
                raise FormatError("limit", "Edited review exceeds 64 MiB")
            parts.extend((fresh.raw[cursor:start], cell))
            cursor = end
        if not parts:
            return fresh.raw
        parts.append(fresh.raw[cursor:])
        return b"".join(parts)
