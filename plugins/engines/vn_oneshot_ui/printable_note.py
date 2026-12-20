# SPDX-License-Identifier: GPL-3.0-only
"""OneShot native note templates with the original appended puzzle value boundary."""

from dataclasses import dataclass

from scriptneko.sdk import Document, FormatError, Unit

from . import document_utils as text
from .document_utils import mapping

ID = "vn_oneshot_ui:printed-note-template"
CONFIG = {"variant": "oneshot-puzzle-safe-document-v1"}
MAX_BYTES = 32 * 1024


@dataclass(frozen=True)
class Note:
    prefix: str
    content: str
    suffix: str
    newline: str


def layout(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        text.fail("file", "OneShot native printable note requires bounded native bytes")
    try:
        content = raw.decode("utf8", "strict")
    except UnicodeError as error:
        raise FormatError(
            "file", "OneShot native printable note is not UTF-8"
        ) from error
    if any(ord(c) < 32 and c not in "\r\n" or ord(c) == 127 for c in content):
        text.fail(
            "file", "OneShot native printable note contains an unexpected control"
        )
    crlf = content.count("\r\n")
    if content.count("\n") != crlf or content.count("\r") != crlf:
        text.fail(
            "file", "OneShot native printable note must retain its original CRLF layout"
        )
    core = content.strip()
    if not core or "\ufeff" in core:
        text.fail("file", "OneShot printable note lacks an unambiguous text body")
    lead = len(content) - len(content.lstrip())
    tail = len(content.rstrip())
    return Note(content[:lead], core.replace("\r\n", "\n"), content[tail:], "\r\n")


class PrintableNoteTemplate:
    api_version, version, format_id = 1, "1.0.0", ID

    @staticmethod
    def validate_config(config):
        if mapping(config, 1) != CONFIG:
            text.fail("config", "Expected a OneShot native printable note")

    def parse(self, raw, config):
        self.validate_config(config)
        note = layout(raw)
        return Document(ID, raw, (Unit("note:body", note.content),), note)

    def render(self, document, translations, config):
        if type(document) is not Document:
            text.fail(
                "snapshot", "OneShot printable note requires its original document"
            )
        original = self.parse(document.raw, config)
        if not text.same(original, document):
            text.fail("snapshot", "OneShot printable note snapshot changed")
        values = mapping(translations, 1)
        if values and set(values) != {"note:body"}:
            text.fail("mapping", "Unknown OneShot printable note unit")
        note = original.state
        value = values.get("note:body", note.content)
        if value == note.content:
            return original.raw
        if (
            type(value) is not str
            or len(value) > MAX_BYTES
            or not value.strip()
            or value != value.strip()
        ):
            text.fail(
                "value",
                "OneShot printable note requires a bounded text body without added edge whitespace",
            )
        if any(ord(c) < 32 and c != "\n" or ord(c) == 127 for c in value):
            text.fail("value", "OneShot printable note contains an unsupported control")
        if value.count("\n") != note.content.count("\n"):
            text.fail(
                "value", "OneShot printable note must preserve the original line count"
            )
        try:
            raw = (
                note.prefix + value.replace("\n", note.newline) + note.suffix
            ).encode("utf8", "strict")
        except UnicodeError as error:
            raise FormatError(
                "value", "OneShot printable note is not valid UTF-8"
            ) from error
        fresh = self.parse(raw, config)
        if fresh.state != Note(note.prefix, value, note.suffix, note.newline):
            text.fail(
                "metadata", "OneShot printable note changed the native code boundary"
            )
        return raw
