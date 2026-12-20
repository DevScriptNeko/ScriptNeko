# SPDX-License-Identifier: GPL-3.0-only
"""Native OneShot engine settings labels stored in the installed positional PO."""

from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import document_utils as text
from .document_utils import mapping

ID = "vn_oneshot_ui:internal-desktop-labels"
CONFIG = {"variant": "oneshot-internal-msgstr-index-v1"}
PREFIX = b'msgstr "'
ROW_COUNT = 52
MAX_LINE = 1023
MAX_FILE = 64 * 1024

EXPECTED_CONVERSIONS = {
    19: ("s",),
    30: ("d",),
    31: ("d", "c"),
    32: ("d", "c"),
    33: ("s",),
}
CONVERSION = re.compile(r"%(?:%|[sdc])")


def format_signature(value):
    pieces = CONVERSION.findall(value)
    if any("%" in more for more in CONVERSION.split(value)):
        text.fail("placeholder", "OneShot label uses an unsupported printf conversion")
    return tuple(piece[1] for piece in pieces if piece != "%%")


def decode_target(value):
    """Decode only the two native C++ text-table escape sequences."""
    return re.sub(r'\\(["\\])', r"\1", value.decode("utf8", "strict"))


def encode_target(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').encode("utf8", "strict")


def verify_target(value, row):
    if (
        type(value) is not str
        or not value.strip()
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        text.fail(
            "value", "OneShot engine labels require a printable single-line string"
        )
    if len(value) >= MAX_LINE or format_signature(value) != EXPECTED_CONVERSIONS.get(
        row, ()
    ):
        text.fail(
            "placeholder",
            "OneShot engine label must preserve its native printf arguments",
        )
    try:
        return encode_target(value)
    except UnicodeError as error:
        raise FormatError("value", "OneShot engine label is not valid UTF-8") from error


@dataclass(frozen=True)
class Row:
    index: int
    start: int
    end: int
    line_bytes: int
    value: str


def rows(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_FILE:
        text.fail("file", "OneShot engine label table requires bounded native bytes")
    result = []
    offset = 0
    for physical in raw.split(b"\n"):
        extent = len(physical) + 1
        line = physical.removesuffix(b"\r")
        if len(physical) >= MAX_LINE or b"\r" in line or b"\0" in line:
            text.fail("line", "OneShot engine label table has an invalid physical line")
        if line.startswith(PREFIX):
            position = line.rfind(b'"')
            if position < len(PREFIX):
                text.fail("line", "OneShot engine label row has no final quote")
            try:
                value = decode_target(line[len(PREFIX) : position])
            except UnicodeError as error:
                raise FormatError(
                    "file", "OneShot engine label table is not UTF-8"
                ) from error
            result.append(
                Row(len(result), offset + len(PREFIX), offset + position, extent, value)
            )
        offset += extent
    if len(result) != ROW_COUNT or result[0].value:
        text.fail(
            "table", "OneShot native label indices differ from the qualified table"
        )
    for row in result[1:]:
        verify_target(row.value, row.index)
    return tuple(result[1:])


class InternalDesktopLabels:
    api_version, version, format_id = 1, "1.0.0", ID

    @staticmethod
    def validate_config(config):
        if mapping(config, 1) != CONFIG:
            text.fail("config", "Expected a native OneShot positional label table")

    def parse(self, raw, config):
        self.validate_config(config)
        layout = rows(raw)
        return Document(
            ID,
            raw,
            tuple(
                Unit(f"ui:{row.index}", row.value, order=i)
                for i, row in enumerate(layout)
            ),
            layout,
        )

    def render(self, document, translations, config):
        if type(document) is not Document:
            text.fail(
                "snapshot", "OneShot engine label table requires its original document"
            )
        original = self.parse(document.raw, config)
        if not text.same(original, document):
            text.fail("snapshot", "OneShot engine label table snapshot changed")
        values = mapping(translations, len(original.units))
        if set(values) - {u.key for u in original.units}:
            text.fail("mapping", "Unknown OneShot engine label index")
        output = []
        cursor = 0
        for unit, row in zip(original.units, original.state, strict=True):
            value = values.get(unit.key, unit.source)
            if value == unit.source:
                continue
            target = verify_target(value, row.index)
            if row.line_bytes - (row.end - row.start) + len(target) > MAX_LINE:
                text.fail("line", "OneShot engine label exceeds the native byte limit")
            output.extend((original.raw[cursor : row.start], target))
            cursor = row.end
        if not output:
            return original.raw
        rebuilt = b"".join((*output, original.raw[cursor:]))
        fresh = self.parse(rebuilt, config)
        if [(u.key, u.source) for u in fresh.units] != [
            (u.key, values.get(u.key, u.source)) for u in original.units
        ]:
            text.fail("identity", "OneShot engine label edit affected other labels")
        return rebuilt
