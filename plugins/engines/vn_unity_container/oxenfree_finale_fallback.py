# SPDX-License-Identifier: GPL-3.0-only
"""Pinned English finale description fallbacks in a Unity scene object."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import Document, FormatError, Unit
from plugins.vn_unity_container.death_mark_ii import packed, string
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.oxenfree_dialogue import CONTROLS
from plugins.vn_unity_container.snapshot import same


FORMAT = "vn_unity_container:oxenfree-finale-fallback"
CONFIG = {"variant": "oxenfree-unity6-finale-fallback-v1"}
MEMBER = "class-114/path-p497.object"
SOURCE = "OXENFREE_Data/level23"
SOURCE_SHA = "ef1fe3e8356bc40eccb418706401d95512dc44c546e75e472a3c866dac61914c"
OBJECT_SHA = "a29ef9f33e0ee6984347946ca6a6b70224091ed0a53f012ea62441a53c4eae72"
STRUCTURE_SHA = "6364af5badbcc327bf1194a748e2a1a3e0460611fbcd08f68a3e316fb5b2f9e6"
FIELD_LIMIT = 2048
ROW_COUNT = 17
TEXT_COUNT = 14


@dataclass(frozen=True, slots=True)
class Span:
    key: str
    localization_id: str
    start: int
    end: int


def extract(raw):
    if (type(raw) is not bytes or not 2200 <= len(raw) <= 32000
            or unpack_from("<iq", raw, 16) != (1, 2055)
            or unpack_from("<I", raw, 92)[0] != ROW_COUNT):
        raise FormatError("variant", "Expected the pinned OXENFREE FinalePhotoCamera")
    at, previous, spans, units = 96, 0, [], []
    structure = sha256()
    for _ in range(ROW_COUNT):
        key, begin = string(raw, at, 128)
        value, end = string(raw, begin, FIELD_LIMIT)
        localization_id, at = string(raw, end, 128)
        at += 12  # Talk Script PPtr.
        for _ in range(4):  # Network-choice outcome IDs.
            _, at = string(raw, at, 128)
        at += 12  # Three separately aligned native booleans.
        if value:
            spans.append(Span(key, localization_id, begin, end))
            units.append(Unit(key, value, order=len(units)))
            structure.update(raw[previous:begin])
            previous = end
    structure.update(raw[previous:])
    if (len(raw) - at != 148 or len(units) != TEXT_COUNT
            or structure.hexdigest() != STRUCTURE_SHA):
        raise FormatError("variant", "OXENFREE finale scene metadata differs from the pinned schema")
    return Document(FORMAT, raw, tuple(units), tuple(spans))


class OxenfreeFinaleFallback:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    @staticmethod
    def validate_config(config):
        try:
            valid = dict(configuration(config)) == CONFIG
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise FormatError("config", "Select the exact OXENFREE finale fallback variant")

    def parse(self, raw, config):
        self.validate_config(config)
        return extract(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not same(document, extract(document.raw)):
            raise FormatError("snapshot", "Expected the original OXENFREE finale fallback document")
        try:
            targets = mapping(translations, TEXT_COUNT)
        except ValueError as exc:
            raise FormatError("mapping", "Invalid OXENFREE finale translations") from exc
        old = {unit.key: unit.source for unit in document.units}
        if set(targets) - old.keys():
            raise FormatError("mapping", "Unknown OXENFREE finale fallback")
        chunks, previous = [], 0
        for row in document.state:
            revised = targets.get(row.key, old[row.key])
            if type(revised) is not str or len(revised) > FIELD_LIMIT:
                raise FormatError("bounds", "OXENFREE finale text exceeds its native editor limit")
            if revised == old[row.key]:
                continue
            if (not revised.strip() or "\0" in revised
                    or Counter(CONTROLS.findall(revised)) != Counter(CONTROLS.findall(old[row.key]))):
                raise FormatError("literal", "Retain the native OXENFREE finale format controls")
            try:
                encoded = packed(revised)
            except UnicodeError as exc:
                raise FormatError("encoding", "OXENFREE finale fallback must be UTF-8") from exc
            if len(encoded) > FIELD_LIMIT + 4:
                raise FormatError("bounds", "OXENFREE finale text exceeds its native editor limit")
            chunks.extend((document.raw[previous:row.start], encoded))
            previous = row.end
        return b"".join((*chunks, document.raw[previous:])) if chunks else document.raw
