# SPDX-License-Identifier: GPL-3.0-only
"""Zero Time Dilemma's localized, revision-zero GNU message catalog.

Framing follows the GNU gettext MO specification. Only the English value
plane is mutable. Lookup keys, indexes, hash table and headers are retained.
"""

from collections.abc import Mapping
import re
from struct import Struct

from scriptneko.sdk import Document, Unit

from .dialogue import fail, visible

ID = "vn_zero_escape_cfsi:english-ui-mo"
VARIANT = "ztd-en-gettext-rev0-v1"
HEADER = Struct("<7I")
ENTRY = Struct("<2I")
MAGIC = 0x950412DE
MAX_BYTES = 4 * 1024 * 1024
MAX_VALUE = 64 * 1024
CONTROL = re.compile(r"\{@cbGuideButton:0x[0-9a-f]{2}\}")
MARK = re.compile(r"\{[^{}\r\n]{1,128}\}")


def controls(text):
    items = MARK.findall(text)
    body = MARK.sub("", text)
    if "{" in body or "}" in body or any(not CONTROL.fullmatch(item) for item in items):
        return None
    return items


def strings(raw, table, count, cursor):
    values = []
    for ordinal in range(count):
        length, offset = ENTRY.unpack_from(raw, table + ordinal * ENTRY.size)
        end = offset + length
        if (offset != cursor or length > MAX_VALUE or end >= len(raw)
                or raw[end] or b"\0" in raw[offset:end]):
            fail("bounds", "ZTD MO strings require dense NUL-terminated fields")
        raw_value = raw[offset:end]
        try:
            text = raw_value.decode("utf8")
        except UnicodeDecodeError:
            fail("encoding", "ZTD MO catalog requires UTF-8 strings")
        if "\x04" in text:
            fail("variant", "Context-dependent MO strings are outside this edition")
        values.append(text)
        cursor = end + 1
    return tuple(values), cursor


class ZtdEnglishUi:
    api_version = 1
    format_id = ID
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select the exact ZTD revision-zero English MO variant")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not HEADER.size <= len(raw) <= MAX_BYTES:
            fail("limit", "ZTD MO catalog is absent or exceeds its byte budget")
        magic, revision, count, keys_at, values_at, hash_count, hashes_at = HEADER.unpack_from(raw)
        start = hashes_at + 4 * hash_count
        if (magic != MAGIC or revision != 0 or not 2 <= count <= 4096 or not count <= hash_count <= 16384
                or keys_at != HEADER.size or values_at != keys_at + count * ENTRY.size
                or hashes_at != values_at + count * ENTRY.size or start >= len(raw)):
            fail("variant", "ZTD MO requires the observed revision-zero directory")
        indexes = tuple(value for value, in Struct("<I").iter_unpack(raw[hashes_at:start]) if value)
        if sorted(indexes) != list(range(1, count + 1)):
            fail("variant", "ZTD MO hash table does not cover the original lookup rows")
        keys, translations_start = strings(raw, keys_at, count, start)
        values, end = strings(raw, values_at, count, translations_start)
        if (end != len(raw) or keys[0] or len(set(keys)) != count or sorted(keys) != list(keys)
                or "charset=UTF-8" not in values[0]):
            fail("variant", "ZTD MO lookup table or UTF-8 metadata differs from the observed variant")
        units = tuple(Unit(f"message-{i}", text, order=i)
                      for i, text in enumerate(values) if i and visible(text) and controls(text) is not None)
        return Document(ID, raw, units, (values_at, translations_start, values))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail("contract", "Expected a ZTD English catalog and translation mapping")
        source = self.parse(document.raw, config)
        if source != document or source.state != document.state:
            fail("snapshot", "Catalog projection differs from its source")
        units = {unit.key: unit for unit in source.units}
        if set(translations) - units.keys():
            fail("key", "Replacement is outside the catalog's editable value plane")
        edited = {}
        for key, value in translations.items():
            unit = units[key]
            if value == unit.source:
                continue
            if type(value) is not str or not visible(value) or controls(value) != controls(unit.source):
                fail("control", "Preserve the original ZTD guide-button controls")
            try:
                encoded = value.encode("utf8")
            except UnicodeError:
                fail("encoding", "Replacement requires valid UTF-8 text")
            if len(encoded) > MAX_VALUE:
                fail("limit", "Replacement exceeds the native value budget")
            edited[unit.order] = encoded
        if not edited:
            return source.raw
        table, start, values = source.state
        output = bytearray(source.raw[:start])
        for i, text in enumerate(values):
            value = edited.get(i)
            if value is None:
                value = text.encode("utf8")
            if len(output) + len(value) + 1 > MAX_BYTES:
                fail("limit", "Edited ZTD MO exceeds its projected byte budget")
            ENTRY.pack_into(output, table + i * ENTRY.size, len(value), len(output))
            output.extend(value + b"\0")
        result = bytes(output)
        after = self.parse(result, config)
        if tuple((u.key, u.source) for u in after.units) != tuple(
                (u.key, translations.get(u.key, u.source)) for u in source.units):
            fail("projection", "Replacement changed the catalog's editable row set")
        return result

