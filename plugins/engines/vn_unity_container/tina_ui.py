"""Pinned English Tina contextual strings, including quoted continuations.

Independent UTF-8 field/quoted-line parser; no game code is incorporated.
SPDX-License-Identifier: GPL-3.0-only
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import re
import struct
import unicodedata

from scriptneko.sdk import Document, Unit, FormatError
from .simple_textasset import decode, encode
from .freeze import configuration, mapping
from .snapshot import same

FORMAT = "vn_unity_container:tina-english-context"
VARIANT = "tina-unity2017-en-context-continuations-v1"
NOTES_VARIANT = "tina-unity2017-en-notes-opaque-records-v1"
OPAQUE_NOTES = {
    "CONFIGSETTING.NOTE.NOTETEXT.NOTE009": "d948bc0e40674f3fcc5bee2cc6d0f4a6deb4c7749f235d7836a6e2dd33931516",
    "CONFIGSETTING.NOTE.NOTETEXT.NOTE013": "fe73b0274f5cf7883464c763bcb9a1a5b3b43984c4265d0bba390f22bf916e36",
    "CONFIGSETTING.NOTE.NOTETEXT.NOTE027": "22f02a396a566c6ed5f67eaa825f627a0e4148a62d308818d6fa366aac12feef",
    "CONFIGSETTING.NOTE.NOTETEXT.NOTE048": "759c0b21a377528ff9683b182422a87d4f414361198512a41ef074db272e4103",
}
NAMES = frozenset(
    (
        "ChapterTextEN",
        "SoundTitleEN",
        "SystemTextEN",
        "SoundDescEN",
        "NoteTitleSC",
        "NoteOtherSC",
    )
)
MAX_ROWS, MAX_TEXT = 10000, 65536
CONTEXT = re.compile(r"[A-Za-z0-9_.-]{1,256}")


def fail(code, message):
    raise FormatError(code, message)


def plain(value):
    return (
        type(value) is str
        and 0 < len(value) <= MAX_TEXT
        and bool(value.strip())
        and not any(
            c in "[]<>\\{}#@|^~"
            or c != "\n"
            and unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
            for c in value
        )
    )


def quote(raw):
    if not raw.startswith(b'"') or not raw.endswith(b'"'):
        fail("syntax", "Expected one complete native quoted value")
    at = 1
    while at < len(raw) - 1:
        byte = raw[at]
        if byte < 32 or byte == 34:
            fail("syntax", "Unescaped control or quote in native value")
        if byte == 92:
            at += 1
            if at >= len(raw) - 1 or raw[at] not in (110, 34):
                fail("syntax", "Unqualified native string escape")
        at += 1
    try:
        value = json.loads(raw.decode("utf8"))
    except (ValueError, UnicodeError) as error:
        raise FormatError("encoding", "Invalid UTF-8 quoted value") from error
    if type(value) is not str or len(value) > MAX_TEXT:
        fail("limit", "Native quoted value exceeds its bound")
    return value


@dataclass(frozen=True)
class Row:
    key: str
    value: str
    start: int
    end: int


def rows(raw, *, opaque=None):
    if type(raw) is not bytes or len(raw) > 1024**2:
        fail("limit", "Bounded immutable contextual script required")
    result, contexts = [], set()
    opaque = {} if opaque is None else opaque
    context, values, start, end, position, context_start = None, None, 0, 0, 0, 0
    seen_opaque = set()

    def flush():
        nonlocal context, values
        if context is None:
            return
        if context in opaque:
            if sha256(raw[context_start:position]).hexdigest() != opaque[context]:
                fail("opaque", "An immutable malformed note record changed")
            seen_opaque.add(context)
            context, values = None, None
            return
        if values is None:
            fail("syntax", "Native context has no value")
        value = "".join(values)
        if len(value) > MAX_TEXT:
            fail("limit", "Joined contextual value exceeds its bound")
        if plain(value):
            result.append(Row(f"entry-{len(contexts):06d}", value, start, end))
        elif value.strip():
            fail("syntax", "Unqualified control or markup in selected English UI")
        context, values = None, None

    for original in raw.splitlines(keepends=True):
        line = original.rstrip(b"\r\n")
        if context in opaque and not line.startswith(b"msgctxt "):
            position += len(original)
            continue
        if not line or line.startswith(b"#"):
            flush()
        elif line.startswith(b"msgctxt "):
            flush()
            context = quote(line[8:])
            if (
                CONTEXT.fullmatch(context) is None
                or context in contexts
                or len(contexts) >= MAX_ROWS
            ):
                fail("syntax", "Invalid, duplicate or excessive context keys")
            contexts.add(context)
            context_start = position
        elif line.startswith(b"msgstr "):
            if context is None or values is not None:
                fail("syntax", "Unpaired or duplicate value")
            values = [quote(line[7:])]
            start, end = position + 7, position + len(line)
        elif line.startswith(b'"'):
            if context is None or values is None:
                fail("syntax", "Continuation is outside its native value")
            values.append(quote(line))
            end = position + len(line)
        else:
            fail("syntax", "Unknown contextual line grammar")
        position += len(original)
    flush()
    if not contexts:
        fail("syntax", "No native contextual records")
    if seen_opaque != set(opaque):
        fail("opaque", "An exact immutable malformed note record is missing")
    return tuple(result)


class TinaUiFormat:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @staticmethod
    def validate_config(value):
        try:
            actual = configuration(value)
        except ValueError as error:
            raise FormatError("config", "Invalid Tina UI configuration") from error
        if dict(actual) not in ({"variant": VARIANT}, {"variant": NOTES_VARIANT}):
            fail("config", "Select the explicit English Tina contextual variant")

    def parse(self, raw, config):
        try:
            actual = configuration(config)
        except ValueError as error:
            raise FormatError(
                "config", "Invalid bounded Tina UI configuration"
            ) from error
        self.validate_config(actual)
        if self.cancellation is not None:
            self.cancellation.check()
        native = decode(raw)
        size = struct.unpack_from("<i", native.prefix)[0]
        name = native.prefix[4 : 4 + size].decode("utf8")
        notes = actual["variant"] == NOTES_VARIANT
        if (notes and name != "NoteTextSC") or (not notes and name not in NAMES):
            fail(
                "variant", "Select one of the native English resource-folder UI objects"
            )
        selected = rows(
            native.text.encode("utf8"), opaque=OPAQUE_NOTES if notes else None
        )
        return Document(
            FORMAT,
            raw,
            tuple(Unit(r.key, r.value, order=i) for i, r in enumerate(selected)),
            selected,
        )

    def render(self, document, translations, config):
        if type(document) is not Document:
            fail("snapshot", "Expected original contextual document")
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Native contextual snapshot changed")
        try:
            changes = mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError(
                "mapping", "Invalid bounded contextual targets"
            ) from error
        known = {u.key: u.source for u in baseline.units}
        if any(
            k not in known or not plain(v) or v.count("\n") != known[k].count("\n")
            for k, v in changes.items()
        ):
            fail("text", "Preserve native line-break packets and bounded plain UI text")
        if sum(len(v.encode("utf8")) for v in changes.values()) > 1024**2:
            fail("limit", "Aggregate UI targets exceed the native script budget")
        native = decode(baseline.raw)
        raw, pieces, at, amount = native.text.encode("utf8"), [], 0, 0
        for row in baseline.state:
            target = changes.get(row.key, row.value)
            value = (
                raw[row.start : row.end]
                if target == row.value
                else json.dumps(target, ensure_ascii=False).encode("utf8")
            )
            amount += row.start - at + len(value)
            if amount > 1024**2:
                fail("limit", "Edited UI script exceeds its native byte budget")
            pieces.extend((raw[at : row.start], value))
            at = row.end
        if amount + len(raw) - at > 1024**2:
            fail("limit", "Edited UI script exceeds its native byte budget")
        pieces.append(raw[at:])
        output = encode(native, b"".join(pieces).decode("utf8"))
        fresh = self.parse(output, config)
        if [(u.key, u.source) for u in fresh.units] != [
            (u.key, changes.get(u.key, u.source)) for u in baseline.units
        ]:
            fail("snapshot", "Native contextual result changed its identities")
        if not same(document, baseline):
            fail("snapshot", "Contextual caller snapshot changed during capture")
        return output
