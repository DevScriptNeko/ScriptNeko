"""Controlled native English LocaData with read-only speaker facts.

SPDX-License-Identifier: GPL-3.0-only
"""

from collections.abc import Mapping
from dataclasses import dataclass
import json
import re
from struct import Struct, pack
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit
from .iffound_loca_policy import parse as read_object, MAX_BYTES
from .iffound_locales import LOCALE_SLOTS

FORMAT = "vn_unity_container:iffound-controlled-en"
VARIANT = "iffound-native-en-controlled-rows-v1"
LOCALIZED_FORMAT = "vn_unity_container:iffound-controlled-locales"
LOCALIZED_VARIANT = "iffound-native-localized-controlled-rows-v1"
MAGIC = b"SNIFLNK1"
HEADER = Struct("<8sI")
MARKUP = re.compile(
    r"<[^<>\r\n]*>|\{[^{}\r\n]*\}|\[[^\[\]\r\n]*\]|[<>{}\[\]@\\]|[\x00-\x1f\x7f\u200b\xa0]"
)
MAX_LABELS = 256 * 1024


def fail(code, message):
    raise FormatError(code, message)


def controls(value):
    return MARKUP.findall(value)


def allowed(value):
    return (
        type(value) is str
        and 0 < len(value) <= 65536
        and bool(value.strip())
        and not any(
            (
                unicodedata.category(c) in ("Cs", "Cn", "Zl", "Zp")
                or (unicodedata.category(c) == "Cf" and c != "\u200b")
            )
            for c in value
        )
    )


def projection(raw, labels):
    data = json.dumps(
        sorted(labels.items()), ensure_ascii=False, separators=(",", ":")
    ).encode("utf8")
    if not 0 < len(raw) <= MAX_BYTES or len(data) > MAX_LABELS:
        fail("limit", "If Found text projection exceeds its bounds")
    return HEADER.pack(MAGIC, len(data)) + data + raw


def split(raw):
    if (
        type(raw) is not bytes
        or not HEADER.size + 2 < len(raw) <= MAX_BYTES + MAX_LABELS + HEADER.size
    ):
        fail("limit", "If Found needs a bounded English native projection")
    magic, size = HEADER.unpack_from(raw)
    end = HEADER.size + size
    if magic != MAGIC or not 2 <= size <= MAX_LABELS or end >= len(raw):
        fail("layout", "Invalid If Found actor projection")
    try:
        rows = json.loads(raw[HEADER.size : end].decode("utf8"))
    except (ValueError, RecursionError) as e:
        raise FormatError("layout", "Invalid If Found actor records") from e
    if type(rows) is not list or len(rows) > 10000:
        fail("layout", "Invalid If Found actor count")
    labels = {}
    for row in rows:
        if (
            type(row) is not list
            or len(row) != 2
            or type(row[0]) is not int
            or not 0 <= row[0] < 10000
            or row[0] in labels
            or type(row[1]) is not str
            or not 0 < len(row[1]) <= 128
            or not row[1].isprintable()
        ):
            fail("layout", "Invalid If Found native actor identity")
        labels[row[0]] = row[1]
    return raw[end:], labels


@dataclass(frozen=True)
class Snapshot:
    native: object
    labels: tuple


class IfFoundControlledEnglish:
    api_version = 1
    format_id = FORMAT
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select the exact If Found English row variant")

    def selected_locale(self, config):
        return "en"

    def parse(self, raw, config):
        self.validate_config(config)
        native, labels = split(raw)
        try:
            obj = read_object(native, locale=self.selected_locale(config))
        except (ValueError, OverflowError) as e:
            raise FormatError("layout", "Invalid native If Found LocaData") from e
        if any(i >= len(obj.rows) for i in labels):
            fail("layout", "If Found actor points outside native English rows")
        units = tuple(
            Unit(f"row-{i:04d}", row.text, speaker=labels.get(i), order=j)
            for j, (i, row) in enumerate(
                (i, row) for i, row in enumerate(obj.rows) if allowed(row.text)
            )
        )
        return Document(
            self.format_id, raw, units, Snapshot(obj, tuple(sorted(labels.items())))
        )

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail("snapshot", "Expected an original If Found text projection")
        baseline = self.parse(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail("snapshot", "If Found snapshot changed")
        known = {u.key: u.source for u in baseline.units}
        edits = dict(translations)
        if edits.keys() - known.keys():
            fail("literal", "Unknown If Found text identity")
        for key, value in edits.items():
            if not allowed(value) or controls(known[key]) != controls(value):
                fail("literal", "Preserve native If Found markup and delimiters")
        native = baseline.state.native
        parts = []
        cursor = 0
        for i, row in enumerate(native.rows):
            value = edits.get(f"row-{i:04d}", row.text)
            if value == row.text:
                continue
            data = value.encode("utf8")
            parts.extend(
                (
                    native.raw[cursor : row.begin],
                    pack("<i", len(data)) + data + b"\0" * (-len(data) % 4),
                )
            )
            cursor = row.end
        if not parts:
            return document.raw
        parts.append(native.raw[cursor:])
        changed = b"".join(parts)
        if len(changed) > MAX_BYTES:
            fail("limit", "If Found English object exceeds its byte budget")
        result = projection(changed, dict(baseline.state.labels))
        fresh = self.parse(result, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, edits.get(u.key, u.source), u.speaker) for u in baseline.units
        ]:
            fail("verify", "If Found text identity or speaker changed")
        return result


class IfFoundControlledLocales(IfFoundControlledEnglish):
    format_id = LOCALIZED_FORMAT

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "locale"}
                or config["variant"] != LOCALIZED_VARIANT or type(config["locale"]) is not str
                or config["locale"] not in LOCALE_SLOTS):
            fail("config", "Select an admitted native If Found locale")

    def selected_locale(self, config):
        return config["locale"]
