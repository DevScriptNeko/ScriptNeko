"""Native English SeaBed story plus literal save-title attributes.

The source FBFMacro role is readonly; no TJS or game code is evaluated.
SPDX-License-Identifier: GPL-3.0-only
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import re
import struct
import unicodedata

from scriptneko.sdk import Document, Unit, FormatError
from .seabed_textasset import (
    SeaBedKagTextAsset,
    textasset,
    english_lines,
    MAX_BODY,
    VARIANT as STORY,
)

FORMAT = "vn_kirikiri:seabed-en-story-titles"
VARIANT = "seabed-english-story-literal-titles-v1"
MACRO_SHA256 = "60cdda195bbac4a389023ede780099ed1de79e465bd8916ab911c644f25014c5"
MAX_UNITS, MAX_TITLE = 100000, 4096
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def fail(code, message):
    raise FormatError(code, message)


def same(a, b, depth=0):
    if depth > 128 or type(a) is not type(b):
        return False
    if is_dataclass(b):
        return all(
            same(getattr(a, f.name, None), getattr(b, f.name), depth + 1)
            for f in fields(b)
        )
    if type(b) is tuple:
        return len(a) == len(b) and all(same(x, y, depth + 1) for x, y in zip(a, b))
    return a == b


def literal(value):
    return (
        type(value) is str
        and 0 < len(value) <= MAX_TITLE
        and bool(value.strip())
        and value == value.strip()
        and not any(
            c in "[]\\%&{}" or unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
            for c in value
        )
    )


@dataclass(frozen=True)
class Title:
    key: str
    source: str
    start: int
    end: int
    quote: str


def titles(text):
    """Exact whole-line native command and bounded literal attribute grammar."""
    selected = []
    position = 0
    blocked = None
    macro_depth = 0
    for line_no, physical in enumerate(text.splitlines(keepends=True), 1):
        line = physical.rstrip("\r\n")
        body = line.lstrip(" \t")
        base = position + len(line) - len(body)
        position += len(physical)
        if body.startswith(";"):
            continue
        if blocked is not None:
            if body.strip() in (f"[{blocked}]", f"@{blocked}"):
                blocked = None
            continue
        if body.strip() in ("[iscript]", "@iscript", "[ignore]", "@ignore"):
            blocked = "endscript" if "iscript" in body else "endignore"
            continue
        if re.match(r"(?:\[|@)macro(?:\s|\])", body):
            macro_depth += 1
        if macro_depth:
            if "[endmacro]" in body or body.strip() == "@endmacro":
                macro_depth -= 1
            continue
        if not body.startswith("[fbfstoretitle "):
            continue
        if not body.endswith("]"):
            fail(
                "title_syntax", "Native save-title command must remain one bounded line"
            )
        at = len("[fbfstoretitle")
        stop = len(body) - 1
        values = {}
        for _ in range(16):
            while at < stop and body[at] in " \t":
                at += 1
            if at == stop:
                break
            match = KEY.match(body, at)
            if match is None:
                fail("title_syntax", "Invalid native title attribute name")
            name = match.group()
            at = match.end()
            if name in values:
                fail("title_syntax", "Duplicate native title attribute")
            while at < stop and body[at] in " \t":
                at += 1
            if at == stop or body[at] != "=":
                fail("title_syntax", "Missing native attribute separator")
            at += 1
            while at < stop and body[at] in " \t":
                at += 1
            if at == stop:
                fail("title_syntax", "Missing native attribute value")
            start = at
            delimiter = body[at] if body[at] in "\"'" else None
            if delimiter is not None:
                end = body.find(delimiter, at + 1, stop)
                if end < 0:
                    fail("title_syntax", "Unterminated native quoted attribute")
                value = body[at + 1 : end]
                at = end + 1
            else:
                while at < stop and body[at] not in " \t":
                    at += 1
                value = body[start:at]
            if at < stop and body[at] not in " \t":
                fail("title_syntax", "Unseparated native title attributes")
            values[name] = (value, base + start, base + at, delimiter)
        else:
            fail("limit", "Too many native title attributes")
        if "eng" not in values:
            fail(
                "title_syntax",
                "Qualified title command lacks its explicit English field",
            )
        value, start, end, delimiter = values["eng"]
        if delimiter is None or not literal(value):
            fail(
                "title_literal",
                "English title is not a qualified native quoted literal",
            )
        selected.append(
            Title(f"ui-title-line-{line_no:06d}", value, start, end, delimiter)
        )
        if len(selected) > MAX_UNITS:
            fail("limit", "Too many native title fields")
    return tuple(selected)


@dataclass(frozen=True)
class Snapshot:
    prefix: bytes
    story: Document | None
    titles: tuple


class SeaBedEnglishTitles:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    def __init__(self):
        self.legacy = SeaBedKagTextAsset()

    @staticmethod
    def validate_config(config):
        if (
            not isinstance(config, Mapping)
            or len(config) != 1
            or any(
                type(k) is not str
                or k != "variant"
                or type(v) is not str
                or v != VARIANT
                for k, v in config.items()
            )
        ):
            fail("config", "Select the exact English SeaBed story/title variant")

    def parse(self, raw, config):
        self.validate_config(config)
        prefix, body = textasset(raw)
        try:
            text = body[2:].decode("utf-16-le", "strict")
        except UnicodeError as error:
            raise FormatError("encoding", "Invalid native UTF-16LE source") from error
        count = struct.unpack_from("<I", prefix)[0]
        if (
            prefix[4 : 4 + count] == b"FBFMacro"
            and sha256(raw).hexdigest() != MACRO_SHA256
        ):
            fail("macro_context", "The readonly native title/language macro differs")
        story = (
            self.legacy.parse(raw, {"variant": STORY}) if english_lines(text) else None
        )
        selected = titles(text)
        units = [] if story is None else list(story.units)
        first_order = len(units)
        units.extend(
            Unit(t.key, t.source, order=first_order + i) for i, t in enumerate(selected)
        )
        if len(units) > MAX_UNITS:
            fail("limit", "Combined native text exceeds its unit budget")
        return Document(FORMAT, raw, tuple(units), Snapshot(prefix, story, selected))

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail("snapshot", "Expected an original native SeaBed text document")
        before = self.parse(document.raw, config)
        if not same(document, before):
            fail("snapshot", "Native SeaBed text snapshot changed")
        if not isinstance(translations, Mapping):
            fail("mapping", "Native targets require a bounded mapping")
        known = {u.key: u.source for u in before.units}
        targets = {}
        amount = 0
        for key, value in translations.items():
            if (
                type(key) is not str
                or key not in known
                or key in targets
                or len(targets) >= MAX_UNITS
                or type(value) is not str
                or len(value) > MAX_BODY // 2
            ):
                fail("mapping", "Invalid bounded native text target")
            try:
                amount += len(value.encode("utf-16-le", "strict"))
            except UnicodeError as error:
                raise FormatError(
                    "encoding", "Invalid native target Unicode"
                ) from error
            if amount > MAX_BODY:
                fail("limit", "Aggregate native targets exceed the source byte budget")
            targets[key] = value
        if not same(document, before):
            fail("snapshot", "Caller changed native text during target capture")
        title_keys = {t.key for t in before.state.titles}
        story_targets = {k: v for k, v in targets.items() if k not in title_keys}
        current = (
            document.raw
            if before.state.story is None
            else self.legacy.render(
                before.state.story, story_targets, {"variant": STORY}
            )
        )
        prefix, body = textasset(current)
        text = body[2:].decode("utf-16-le", "strict")
        spans = titles(text)
        if [(t.key, t.source) for t in spans] != [
            (t.key, t.source) for t in before.state.titles
        ]:
            fail("snapshot", "Story edits changed native title fields")
        edits = []
        for span in spans:
            value = targets.get(span.key, span.source)
            if not literal(value):
                fail("title_literal", "Preserve bounded literal native title text")
            if value == span.source:
                continue
            delimiter = (
                span.quote
                if span.quote not in value
                else "'" if "'" not in value else '"' if '"' not in value else None
            )
            if delimiter is None:
                fail(
                    "title_literal",
                    "Native title syntax cannot represent both quote delimiters",
                )
            edits.append((span.start, span.end, delimiter + value + delimiter))
        if edits:
            parts = []
            at = 0
            for start, end, value in edits:
                parts.extend((text[at:start], value))
                at = end
            parts.append(text[at:])
            changed = b"\xff\xfe" + "".join(parts).encode("utf-16-le", "strict")
            if len(changed) > MAX_BODY:
                fail("limit", "Native title edits exceed their source byte budget")
            current = prefix + struct.pack("<I", len(changed)) + changed
            current += bytes(-len(current) % 4)
        fresh = self.parse(current, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, targets.get(u.key, u.source), u.speaker) for u in before.units
            if u.key in title_keys or targets.get(u.key, u.source) != ""
        ]:
            fail(
                "snapshot",
                "Native story/title result changed its projection identities",
            )
        if not same(document, before):
            fail("snapshot", "Native source snapshot changed during render")
        return current
