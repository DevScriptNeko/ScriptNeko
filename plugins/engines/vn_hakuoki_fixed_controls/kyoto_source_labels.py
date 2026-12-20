# SPDX-License-Identifier: GPL-3.0-only
"""Exact-source Kyoto roster labels projected through the fixed native controls."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json
import re

from scriptneko.sdk import FormatError

from .dialogue import VARIANT as BASE_VARIANT
from .edo_display_labels import EdoDisplayLabels
from .native_stcm import fail, instructions, literal_argument


ID = "vn_hakuoki_fixed_controls:kyoto-source-labels"
CONFIG = {"variant": BASE_VARIANT}
STORY_SHA = "7c4f5c0e5caf1287ab0404caa27d0340e7c4b2d086aed0b812c223cb43f6ebb9"
# This is filled by the deterministic metadata builder.
ADMISSION_SHA = "3e75aaab0c7998b8e8c634e18215a67b1460eb91ae2582f294529bc549bc5628"
HEX = re.compile(r"[0-9a-f]{64}")


def source_records():
    from .kyoto_source_admission import RECORDS_JSON

    raw = RECORDS_JSON.encode("ascii")
    if not 0 < len(raw) <= 4 * 1024**2 or sha256(raw).hexdigest() != ADMISSION_SHA:
        fail("edition", "Kyoto source admission metadata differs from the reviewed edition")
    index = json.loads(raw)
    if index["story_sha256"] != STORY_SHA or len(index["records"]) != 95:
        fail("edition", "Kyoto source admission metadata does not identify the reviewed archive")

    native, witnesses = [], {}
    for script, entries in index["records"]:
        header, digest, size, references = script
        if (not HEX.fullmatch(header) or not HEX.fullmatch(digest) or digest in witnesses
                or type(size) is not int or not 128 <= size <= 8 * 1024**2
                or len(references) > 100000 or len({ref for ref, _ in references}) != len(references)
                or any(type(ref) is not int or type(pointer) is not int or ref % 4 or pointer % 4
                       or not 112 <= ref <= size - 4 or not 112 <= pointer <= size - 16
                       for ref, pointer in references)):
            fail("edition", "Kyoto source record has out-of-range script metadata")
        native.append((header, digest, size, tuple(tuple(pair) for pair in references)))
        labels = {}
        for message, ordinal, identity, setter in entries:
            if (any(type(x) is not int for x in (message, ordinal, setter)) or message in labels
                    or not 112 <= setter < message <= size - 16 or setter % 4 or message % 4
                    or not 0 <= ordinal < 79 or not HEX.fullmatch(identity)):
                fail("edition", "Kyoto source record has invalid name-list evidence")
            labels[message] = (setter, identity)
        witnesses[digest] = labels
    if sum(len(e) for e in witnesses.values()) != 11558:
        fail("edition", "Kyoto source name-list evidence has an unexpected size")
    return tuple(native), witnesses


class KyotoSourceLabels(EdoDisplayLabels):
    format_id = ID

    def __init__(self):
        native, self.witnesses = source_records()
        super().__init__(native)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail("config", "Select the reviewed fixed-control Kyoto source variant")

    def canonical_source(self, raw, edited):
        try:
            return super().canonical_source(raw, edited)
        except FormatError as error:
            if error.code == "edition":
                raise FormatError("edition", "Kyoto script is outside the exact native source edition") from error
            raise

    def parse(self, raw, config):
        self.validate_config(config)
        base = self.base.parse(raw, CONFIG)
        digest = sha256(raw).hexdigest()
        source = raw if digest in self.source_pins else self.canonical_source(raw, base)
        records = self.witnesses[sha256(source).hexdigest()]
        rows = {row.offset: row for row in instructions(source)} if records else {}
        labels = {}
        for offset, (setter, identity) in records.items():
            value = literal_argument(source, rows[setter])
            if value is None or sha256(value.encode("utf-8")).hexdigest() != identity:
                fail("projection", "Kyoto source has a mismatched name-list label")
            labels[offset] = value
        units = tuple(replace(unit, speaker=labels.get(int(unit.key.split("-")[1]))) for unit in base.units)
        return replace(base, format_id=ID, units=units)

    def render(self, document, translations, config):
        try:
            return super().render(document, translations, config)
        except FormatError as error:
            if error.code == "snapshot":
                raise FormatError("snapshot", "Kyoto source-label metadata differs from the canonical source") from error
            raise
