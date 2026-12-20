# SPDX-License-Identifier: GPL-3.0-only
"""Explicit-English story and native literal ptext/glink/dialog text fields.

The independently implemented field projection follows the observed native
makeTag spacing contract; engine commands, expressions and other fields remain
immutable. No JavaScript or command is evaluated.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, Unit
from .archive import same
from .native_lines import TyranoNativeLines, CONFIG as STORY, LEGACY, literal_map
from .scenario import TyranoScenario, fail, MAX_BYTES

VARIANT = "tyrano5-native-english-story-ui-text-v1"
CONFIG = {"variant": VARIANT}


@dataclass(frozen=True)
class Field:
    key: str
    start: int
    end: int
    quote: str
    value: str


@dataclass(frozen=True)
class Snapshot:
    story: Document
    fields: tuple


def attribute(body):
    """A bounded, inert attribute lexer; unknown syntax never creates a field."""
    name = re.match(r"[a-z]+\b", body)
    if name is None:
        return None
    at, count, found, seen = name.end(), 0, None, set()
    while at < len(body):
        # Native makeTag splits argument tokens on ASCII space, not arbitrary
        # Unicode whitespace. U+2005 belongs inside quoted display values.
        if body[at] != " ":
            return None
        while at < len(body) and body[at] == " ":
            at += 1
        if at == len(body):
            break
        key = re.match(r"[A-Za-z_][A-Za-z_0-9]*", body[at:])
        if key is None or count >= 64:
            return None
        key = key[0]
        if key in seen:
            return None
        seen.add(key)
        count += 1
        at += len(key)
        while at < len(body) and body[at].isspace():
            at += 1
        if at >= len(body) or body[at] != "=":
            return None
        at += 1
        while at < len(body) and body[at].isspace():
            at += 1
        if at == len(body):
            return None
        quote = body[at] if body[at] in "\"'" else None
        if quote:
            start = at + 1
            end = body.find(quote, start)
            if end < 0:
                return None
            if key == "text":
                found = (start, end, quote)
            at = end + 1
        else:
            while at < len(body) and body[at] != " ":
                at += 1
            if key == "text":
                return None
    return found


def logical(value):
    # Native makeTag discards ASCII spaces inside quotes and restores # as =.
    return value.replace(" ", "").replace("#", "=").replace("\u2005", " ")


def admitted(value):
    return (
        bool(value.strip())
        and value != "undefined"
        and len(value) <= 32768
        and not any(ord(c) < 32 or ord(c) == 127 for c in value)
        and not any(c in value for c in "[]<>&%\ufeff\x85\u2028\u2029")
    )


class TyranoEnglishUi:
    api_version = 1
    format_id = "vn_tyrano_electron:ks-native-english-ui"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if (
            not isinstance(config, Mapping)
            or set(config) != {"variant"}
            or type(config.get("variant")) is not str
            or config["variant"] != VARIANT
        ):
            fail("config", "Select the explicit native English story/UI projection")

    def parse(self, raw, config):
        self.validate_config(config)
        story = TyranoNativeLines().parse(raw, STORY)
        state = story.state
        shadow, _ = TyranoNativeLines.shadow(state.original_text)
        fields, counts = [], {}

        def collect(number, line, offset, start, end, name, selected):
            counts[number] = slot = counts.get(number, 0) + 1
            if not selected or name not in {"ptext", "glink", "dialog"}:
                return
            body = line[start:end]
            result = attribute(body)
            if result is None:
                return
            first, last, quote = result
            value = logical(body[first:last])
            if not admitted(value):
                return
            key = f"ui-line-{number:06d}:tag-{slot:04d}:text"
            fields.append(
                Field(
                    key,
                    offset + start + first - 1,
                    offset + start + last + 1,
                    quote,
                    value,
                )
            )
            if len(fields) > 100000:
                fail("limit", "Native UI field count exceeds its budget")

        TyranoScenario().parse(
            state.bom + shadow.encode("utf8"), LEGACY, _on_tag=collect
        )
        units = list(story.units)
        for field in fields:
            units.append(Unit(field.key, field.value, order=len(units)))
        return Document(
            self.format_id, raw, tuple(units), Snapshot(story, tuple(fields))
        )

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail(
                "snapshot",
                "Native English UI requires its original document and literal map",
            )
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Native English UI snapshot changed")
        known = {u.key: u for u in baseline.units}
        translations = literal_map(translations, known)
        if not same(document, baseline):
            fail("snapshot", "Native English UI snapshot changed during map capture")
        if any(type(key) is not str or key not in known for key in translations):
            fail("unknown_key", "Unknown native English UI literal")
        fields = {field.key: field for field in baseline.state.fields}
        targets = {}
        for key, value in translations.items():
            if key not in fields:
                continue
            if type(value) is not str:
                fail("text", "UI target must be Unicode text")
            if value == known[key].source:
                continue
            if (
                not admitted(value)
                or value != value.strip()
                or "#" in value
                or ('"' in value and "'" in value)
            ):
                fail(
                    "text",
                    "UI target cannot introduce expressions, markup or unrepresentable quoting",
                )
            try:
                value.encode("utf8", "strict")
            except UnicodeError as error:
                from scriptneko.sdk import FormatError

                raise FormatError(
                    "text", "UI target contains invalid Unicode"
                ) from error
            quote = fields[key].quote
            if quote in value:
                quote = "'" if quote == '"' else '"'
            targets[key] = quote + value.replace(" ", "\u2005") + quote
        story_changes = {
            key: value for key, value in translations.items() if key not in fields
        }
        output = TyranoNativeLines().render(baseline.state.story, story_changes, STORY)
        if targets:
            # Story edits may move tag offsets; rescan the actual new text.
            current = self.parse(output, config)
            state = current.state.story.state
            pieces, cursor = [], 0
            for field in current.state.fields:
                pieces.extend(
                    (
                        state.original_text[cursor : field.start],
                        targets.get(
                            field.key, state.original_text[field.start : field.end]
                        ),
                    )
                )
                cursor = field.end
            pieces.append(state.original_text[cursor:])
            output = state.bom + "".join(pieces).encode("utf8")
        if len(output) > MAX_BYTES:
            fail("limit", "Native English UI exceeds its byte budget")
        checked = self.parse(output, config)
        expected = [
            (u.key, translations.get(u.key, u.source), u.speaker, u.gender)
            for u in baseline.units
            if translations.get(u.key, u.source) != ""
        ]
        if [(u.key, u.source, u.speaker, u.gender) for u in checked.units] != expected:
            fail(
                "verification",
                "Native English UI changed its declared text/control projection",
            )
        if not same(document, baseline):
            fail("snapshot", "Native English UI snapshot changed during verification")
        return output
