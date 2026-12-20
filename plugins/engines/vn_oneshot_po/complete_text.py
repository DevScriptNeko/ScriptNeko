# SPDX-License-Identifier: GPL-3.0-only
"""Literal PO controls for the pinned native Ruby 2.5 loader; never evaluates Ruby."""

from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import json
import re
import unicodedata
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from .po import FIELD, ROWS, LIMIT
from .pair import mapping

ID = "vn_oneshot_po:complete-english-projection"
VARIANT = "oneshot-native-english-protected-controls-view-v1"
CONFIG = {"variant": VARIANT}
MAX_VIEW = 16 * 1024**2
SPACE = "\0\t\n\v\f\r "


def fail(code, message):
    raise FormatError(code, message)


def same(left, right, depth=0):
    if depth > 128 or type(left) is not type(right):
        return False
    if is_dataclass(right):
        return all(
            same(getattr(left, f.name, None), getattr(right, f.name), depth + 1)
            for f in fields(right)
        )
    if type(right) is tuple:
        return len(left) == len(right) and all(
            same(a, b, depth + 1) for a, b in zip(left, right)
        )
    if isinstance(right, Mapping):
        return set(left) == set(right) and all(
            same(left[k], right[k], depth + 1) for k in right
        )
    return left == right


def native_literal(raw):
    """Read one inert native Ruby quoted literal without executing a language.

    Reject raw interpolation and surrogate escapes, rather than evaluating a
    language. Ruby accepts these common escapes and four-digit Unicode escapes.
    """
    if (
        type(raw) is not bytes
        or not 2 <= len(raw) <= FIELD * 12
        or raw[:1] != b'"'
        or raw[-1:] != b'"'
    ):
        fail("literal", "Expected one bounded quoted PO literal")
    try:
        text = raw.decode("utf8", "strict")
    except UnicodeError as error:
        raise FormatError("literal", "Native PO literal is not UTF-8") from error
    escapes = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }
    parts = []
    at = 1
    while at < len(text) - 1:
        value = text[at]
        if value == "#" and text[at + 1 : at + 2] in ("{", "$", "@"):
            fail("literal", "Ruby interpolation is never admitted")
        if value == "\\":
            if at + 1 >= len(text) - 1:
                fail("literal", "Truncated PO string escape")
            escaped = text[at + 1]
            if escaped == "u":
                if text[at + 2 : at + 3] == "{":
                    end = text.find("}", at + 3)
                    if end < 0 or end - at > 16:
                        fail("literal", "Unqualified native Unicode codepoint escape")
                    part = text[at + 3 : end]
                    if re.fullmatch("[0-9A-Fa-f]{1,6}", part) is None:
                        fail("literal", "Unqualified native Unicode codepoint")
                    following = end + 1
                else:
                    part = text[at + 2 : at + 6]
                    if len(part) != 4 or re.fullmatch("[0-9A-Fa-f]{4}", part) is None:
                        fail("literal", "Unqualified PO Unicode escape")
                    following = at + 6
                point = int(part, 16)
                if not 0 <= point <= 0x10FFFF or 0xD800 <= point <= 0xDFFF:
                    fail(
                        "literal", "Ruby does not admit invalid or surrogate codepoints"
                    )
                parts.append(chr(point))
                at = following
                continue
            if escaped not in escapes:
                fail("literal", "Unqualified native quoted-string escape")
            parts.append(escapes[escaped])
            at += 2
        else:
            if value == '"' or ord(value) < 32:
                fail(
                    "literal",
                    "Native PO literal contains an unescaped delimiter/control",
                )
            parts.append(value)
            at += 1
    value = "".join(parts)
    if len(value) > FIELD:
        fail("literal", "PO literal exceeds its native field bound")
    return value


@dataclass(frozen=True)
class PoRow:
    source: str
    target: str
    referenced: bool
    target_span: tuple


def parse_po(raw):
    if (
        type(raw) is not bytes
        or len(raw) > LIMIT
        or raw.startswith(b"\xef\xbb\xbf")
        or b"\r" in raw.replace(b"\r\n", b"")
    ):
        fail("po", "Invalid bounded native PO source")
    try:
        raw.decode("utf8", "strict")
    except UnicodeError as error:
        raise FormatError("po", "Native PO source is not UTF-8") from error
    result, offset, pending, translated, target_span, referenced, row_referenced = (
        {},
        0,
        None,
        None,
        None,
        False,
        False,
    )

    def commit():
        nonlocal pending, translated, target_span
        if pending is not None:
            if translated is None:
                fail("po", "Native PO entry lacks its target")
            key = zlib.crc32(pending.encode("utf8"))
            if key in result or len(result) >= ROWS:
                fail("po", "Native PO duplicate key, CRC collision or row limit")
            result[key] = PoRow(pending, translated, row_referenced, target_span)
            pending, translated, target_span = None, None, None

    for physical in raw.splitlines(keepends=True):
        line = physical.rstrip(b"\r\n")
        if len(line) > FIELD * 12 + 8:
            fail("po", "Native PO physical line exceeds its bound")
        if line.startswith(b"msgid "):
            if pending is not None:
                fail("po", "Native PO entry lacks its separator")
            pending = native_literal(line[6:])
            row_referenced = referenced
            referenced = False
        elif line.startswith(b"msgstr "):
            if pending is None or translated is not None:
                fail("po", "Native PO target is orphaned or duplicated")
            translated = native_literal(line[7:])
            target_span = (offset + 7, offset + len(line))
        elif not line or line.startswith(b"#"):
            commit()
            if line.startswith(b"#: "):
                referenced = True
        else:
            fail("po", "Unqualified native PO continuation or command")
        offset += len(physical)
    commit()
    return result


def quote(text):
    if (
        type(text) is not str
        or len(text) > FIELD
        or any(s in text for s in ("#{", "#$", "#@"))
    ):
        fail("literal", "Unsafe or overlong native PO target")
    escapes = {
        '"': '\\"',
        "\\": "\\\\",
        "\b": "\\b",
        "\f": "\\f",
        "\n": "\\n",
        "\r": "\\r",
        "\t": "\\t",
    }
    parts = ['"']
    for char in text:
        point = ord(char)
        if 0xD800 <= point <= 0xDFFF:
            fail("literal", "Native target contains a Unicode surrogate")
        if char in escapes:
            parts.append(escapes[char])
        elif char == "#" or point < 32 or point >= 127:
            parts.append(f"\\u{point:04x}" if point <= 0xFFFF else f"\\u{{{point:x}}}")
        else:
            parts.append(char)
    parts.append('"')
    raw = "".join(parts).encode("ascii")
    if native_literal(raw) != text:
        fail("literal", "Native PO quote did not preserve its literal value")
    return raw


def split_text(text):
    if type(text) is not str or not text or len(text) > FIELD:
        fail("text", "Native text requires a bounded nonempty string")
    at = 0
    if text.startswith("@"):
        space = text.find(" ")
        at = len(text) if space < 0 else space + 1
    elif text.startswith("$"):
        at = 1
    rest = text[at:]
    first = len(rest) - len(rest.lstrip(SPACE))
    last = len(rest.rstrip(SPACE))
    if last < first:
        last = first
    return text[: at + first], rest[first:last], rest[last:]


def controls(text):
    if type(text) is not str or len(text) > FIELD:
        fail("text", "Native text exceeds its field bound")
    result, at = [], 0
    while at < len(text):
        char = text[at]
        if char == "\\":
            start = at
            while at < len(text) and text[at] == "\\":
                at += 1
            if at - start > 64 or at == len(text):
                fail("control", "Unqualified native backslash run")
            op = text[at]
            if op in "cv":
                match = re.match(r"[cv]\[[0-9]{1,8}\]", text[at:])
                if match is None:
                    fail("control", "Unqualified native variable/color operand")
                at += len(match[0])
            elif op == "@":
                match = re.match(r"@[A-Za-z0-9_]{1,64}", text[at:])
                if match is None:
                    fail("control", "Unqualified inline native portrait operand")
                at += len(match[0])
            elif op == "n" and re.match(r"n\[[0-9]{1,8}\]", text[at:]):
                at += len(re.match(r"n\[[0-9]{1,8}\]", text[at:])[0])
            elif op in "pn.>|lr":
                at += 1
            else:
                fail("control", "Unknown native control sequence")
            result.append(text[start:at])
            continue
        if char == "%":
            start = at
            while at < len(text) and text[at] == "%":
                at += 1
            result.append(text[start:at])
            continue
        if (
            ord(char) < 32
            or ord(char) == 127
            or unicodedata.category(char) in {"Co", "Cf"}
        ):
            result.append(char)
        if unicodedata.category(char) in {"Cs", "Zl", "Zp"} or any(
            s in text[at : at + 2] for s in ("#{", "#$", "#@")
        ):
            fail("text", "Unqualified Unicode or interpolation marker")
        at += 1
    return tuple(result)


def target(source, value):
    if type(value) is not str or len(value) > FIELD:
        fail("text", "Native target must be bounded Unicode text")
    if value == source:
        return
    if value != value.strip(SPACE) or controls(value) != controls(source):
        fail(
            "control", "Native target must preserve ordered controls and edge metadata"
        )
    for marker in ("@", "$", "["):
        if source.startswith(marker) != value.startswith(marker):
            fail("control", "Native target changed a renderer/transport marker")
    if source.startswith("[") and source.endswith("]") and not value.endswith("]"):
        fail("control", "Robot-style text must retain its closing bracket")
    quote(value)


def encode(rows):
    try:
        raw = json.dumps(
            {"version": 2, "rows": rows}, ensure_ascii=False, separators=(",", ":")
        ).encode("utf8")
    except (UnicodeError, ValueError, TypeError, RecursionError) as error:
        raise FormatError(
            "structure", "Native English view must contain bounded Unicode data"
        ) from error
    if len(raw) > MAX_VIEW:
        fail("limit", "Native English projection exceeds its byte budget")
    return raw


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate native view property")
        result[key] = value
    return result


def key_for(text):
    try:
        return zlib.crc32(text.encode("utf8", "strict"))
    except UnicodeError as error:
        raise FormatError("text", "Native source key must be Unicode") from error


INLINE = re.compile(r"\\+@[A-Za-z0-9_]{1,64}")


def parts(body):
    """Partition literal text at native inline portrait operations."""
    controls(body)
    result, start = [], 0
    for match in INLINE.finditer(body):
        result.append((body[start : match.start()], match.group()))
        start = match.end()
    result.append((body[start:], ""))
    return tuple(result)


def core(text):
    left = len(text) - len(text.lstrip(SPACE))
    right = len(text.rstrip(SPACE))
    return text[:left], text[left : max(left, right)], text[max(left, right) :]


def segment_core(value, ordinal):
    left, text, right = core(value)
    if ordinal and not left and text:
        # The native portrait regex consumes adjacent ASCII identifier characters.
        # Freeze its first delimiter; inserting a word before it changes the ID.
        tokens = controls(text)
        delimiter = next(
            (token for token in tokens if text.startswith(token)), text[:1]
        )
        left, text = delimiter, text[len(delimiter) :]
        extra, text, tail = core(text)
        left += extra
        right = tail + right
    return left, text, right


def editable(text):
    """Punctuation/renderer controls alone are not human-language content."""
    bare = text
    for token in controls(text):
        bare = bare.replace(token, "", 1)
    return any(not c.isspace() and c not in "[]" for c in bare)


def row_units(row):
    key, prefix, source, suffix, speakers, translated = row
    native = parts(source)
    if type(speakers) not in (tuple, list) or len(speakers) != len(native):
        fail("structure", "Each native portrait segment needs its own verified link")
    identifiers = [prefix[1:].split(" ", 1)[0] if prefix.startswith("@") else None]
    identifiers.extend(token.lstrip("\\")[1:] for _, token in native[:-1])
    for speaker, identifier in zip(speakers, identifiers, strict=True):
        if speaker is not None and (
            type(speaker) is not str
            or identifier is None
            or speaker.casefold() != identifier.casefold()
            or speaker.casefold() in {"ed", "desktop", "credits"}
        ):
            fail("structure", "Native portrait segment link changed")
    current = parts(translated) if translated is not None else native
    if tuple(t for _, t in current) != tuple(t for _, t in native):
        fail("control", "Native inline portrait sequence changed")
    result = []
    for ordinal, ((original, token), (value, _), speaker) in enumerate(
        zip(native, current, speakers, strict=True)
    ):
        left, text, right = segment_core(original, ordinal)
        if not editable(text):
            if value != original:
                fail("control", "Non-text native portrait segment changed")
            continue
        if (
            not value.startswith(left)
            or not value.endswith(right)
            or len(value) < len(left) + len(right)
        ):
            fail("control", "Native portrait segment edge metadata changed")
        value = value[len(left) : len(value) - len(right) if right else None]
        target(text, value)
        result.append(
            (
                ordinal,
                Unit(
                    f"{key}:{ordinal}",
                    text,
                    target=value if translated is not None and value != text else None,
                    speaker=speaker,
                    order=0,
                ),
            )
        )
    return tuple(result)


@dataclass(frozen=True)
class State:
    digest: bytes
    rows: tuple


class CompleteEnglishProjection:
    api_version = 1
    format_id = ID
    version = "1.0.0"

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail("config", "Select the native English control-preserving projection")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_VIEW:
            fail("limit", "Native English view exceeds its bound")
        try:
            data = json.loads(raw.decode("utf8", "strict"), object_pairs_hook=unique)
        except (UnicodeError, ValueError, TypeError, RecursionError) as error:
            raise FormatError("structure", "Invalid native English view") from error
        if (
            type(data) is not dict
            or set(data) != {"version", "rows"}
            or type(data["version"]) is not int
            or data["version"] != 2
            or type(data["rows"]) is not list
            or len(data["rows"]) > ROWS
        ):
            fail("structure", "Invalid native English view shape")
        rows, units, seen = [], [], set()
        for item in data["rows"]:
            self.cancellation.check()
            if type(item) is not list or len(item) != 6:
                fail("structure", "Invalid native English row")
            key, prefix, source, suffix, speakers, translated = item
            if (
                type(key) is not str
                or re.fullmatch("[0-9a-f]{8}", key) is None
                or key in seen
                or any(type(v) is not str for v in (prefix, source, suffix))
                or not source
                or split_text(prefix + source + suffix) != (prefix, source, suffix)
                or key_for(prefix + source + suffix) != int(key, 16)
            ):
                fail("structure", "Unsafe native English source identity")
            controls(source)
            if translated is not None:
                target(source, translated)
            projected = row_units(item)
            if not projected:
                fail(
                    "structure", "A native English row must contain human-language text"
                )
            seen.add(key)
            rows.append((key, prefix, source, suffix, tuple(speakers), translated))
            for _, unit in projected:
                units.append(
                    Unit(
                        unit.key,
                        unit.source,
                        target=unit.target,
                        speaker=unit.speaker,
                        order=len(units),
                    )
                )
        if encode(data["rows"]) != raw:
            fail("structure", "Native English projection is not canonical")
        return Document(
            self.format_id, raw, tuple(units), State(sha256(raw).digest(), tuple(rows))
        )

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail("snapshot", "Native English projection requires its original document")
        checked = self.parse(document.raw, config)
        if not same(document, checked):
            fail("snapshot", "Native English projection snapshot changed")
        values = mapping(translations, len(checked.units))
        known = {u.key for u in checked.units}
        if set(values) - known or not same(document, checked):
            fail("snapshot", "Native target map or snapshot changed")
        rows = []
        for row in checked.state.rows:
            self.cancellation.check()
            key, prefix, source, suffix, speakers, translated = row
            native = parts(source)
            current = list(parts(translated) if translated is not None else native)
            changed = False
            for ordinal, unit in row_units(row):
                if unit.key not in values or values[unit.key] == unit.target:
                    continue
                value = values[unit.key]
                if value is None:
                    value = unit.source
                target(unit.source, value)
                left, _, right = segment_core(native[ordinal][0], ordinal)
                current[ordinal] = (left + value + right, current[ordinal][1])
                changed = True
            value = (
                "".join(text + token for text, token in current)
                if changed
                else translated
            )
            if value is not None:
                target(source, value)
            rows.append([key, prefix, source, suffix, list(speakers), value])
        output = encode(rows)
        self.parse(output, config)
        if not same(document, checked):
            fail("snapshot", "Native English projection changed during verification")
        return output
