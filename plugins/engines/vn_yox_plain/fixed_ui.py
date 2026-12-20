# SPDX-License-Identifier: GPL-3.0-only
"""Source-pinned voice settings and contiguous track display labels."""
from collections.abc import Mapping
from hashlib import sha256

from .archive import ALIGN, HEADER, RECORD, SIGNATURE, aliases, read, size, write
from .voice_settings import (
    BODY, KEY, OFFSET, RECORDS, SLOT_SIZE, SOURCE_SIZE, fields as voice_fields, label_bytes,
)
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit


ARCHIVE = "vn_yox_plain:musicus-fixed-ui-v2"
FORMAT = "vn_yox_plain:musicus-fixed-ui-en"
ARC_CONFIG = {"variant": "musicus-plain-yox-fixed-en-ui-v2"}
DOC_CONFIG = {"variant": "musicus-en-voice-and-track-labels-v1"}
MEMBER = "ui/voice-and-track-labels.txtcfg"
TRACK_OFFSET = 32 + 441 * 512
SKELETON = "4750277083790f813227c5c6ab25d1313471dccb550cd47efe14c73d64ffbd6b"
RECORD_SKELETON = "40b9ba076132dcb4006f2da88dc154deff4e0e138a0ecc1354f97d3cab79dfda"
FIELDS = (*voice_fields(), *((f"track-{i+1:02d}", TRACK_OFFSET + i * SLOT_SIZE, f"{i+1:02d}")
                             for i in range(99)))


def masked(raw, offset, fields=FIELDS):
    digest, cursor = sha256(), 0
    for _, position, _ in fields:
        start = offset + position
        digest.update(raw[cursor:start])
        cursor = start + SLOT_SIZE
    digest.update(raw[cursor:])
    return digest.hexdigest()


def label_wire(key, text, suffix):
    wire = label_bytes(text, suffix)
    if key.startswith("track-") and any(wire[32:]):
        # The native status formatter has 64 bytes for title, time, suffix
        # and NUL. The unchanged suffix consumes 11 bytes.
        raise FormatError("limit", "Track label exceeds the native display buffer budget")
    return wire


class MusicusFixedUi:
    api_version, version, format_id = 1, "1.0.0", FORMAT
    config, fields, skeleton = DOC_CONFIG, FIELDS, RECORD_SKELETON
    wire = staticmethod(label_wire)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            raise FormatError("config", "Select the exact English voice and track labels")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) != BODY or masked(raw, 0, self.fields) != self.skeleton:
            raise FormatError("layout", "MUSICUS! native UI resource structure changed")
        units = []
        for order, (key, start, suffix) in enumerate(self.fields):
            slot = raw[start:start + SLOT_SIZE]
            try:
                text = slot.split(b"\0", 1)[0].decode("cp932")
            except UnicodeError as exc:
                raise FormatError("encoding", "MUSICUS! UI labels require CP932") from exc
            if self.wire(key, text, suffix) != slot:
                raise FormatError("layout", "MUSICUS! UI label or its number does not occupy its original slot")
            units.append(Unit(key, text, order=order))
        return Document(self.format_id, raw, tuple(units), None)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError("snapshot", "Expected a MUSICUS! UI document")
        original = self.parse(document.raw, config)
        changes = dict(translations)
        if document != original or set(changes) - {unit.key for unit in original.units}:
            raise FormatError("snapshot", "MUSICUS! UI edit includes an unknown or synthetic unit")
        result = bytearray(original.raw)
        for key, position, suffix in self.fields:
            if key in changes:
                result[position:position + SLOT_SIZE] = self.wire(key, changes[key], suffix)
        return bytes(result)


class MusicusFixedUiArchive:
    api_version, version, codec_id, can_write = 1, "1.0.0", ARCHIVE, True
    config, document, skeleton = ARC_CONFIG, MusicusFixedUi, SKELETON

    def __init__(self, check=lambda: None):
        self.check = check

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            raise GameAssetError("config", "Select the exact stored MUSICUS! English UI archive")

    def raw(self, source, config):
        self.validate_config(config)
        self.check()
        if size(source) != SOURCE_SIZE:
            raise GameAssetError("size", "MUSICUS! UI archive size differs from its pinned structure")
        raw = read(source, 0, SOURCE_SIZE)
        signature, directory, count = HEADER.unpack_from(raw)
        if (signature != SIGNATURE or directory % ALIGN or count != RECORDS
                or directory + count * 28 != SOURCE_SIZE or masked(raw, OFFSET, self.document.fields) != self.skeleton):
            raise GameAssetError("layout", "MUSICUS! UI archive metadata differs from its pinned structure")
        entry = RECORD.unpack_from(raw, directory + RECORD.size)
        if entry != (OFFSET, BODY, 0xffffffff, 0):
            raise GameAssetError("layout", "MUSICUS! UI labels require the original plain stored resource")
        self._validate_labels(raw[OFFSET:OFFSET + BODY])
        return raw

    def _validate_labels(self, raw):
        try:
            self.document().parse(raw, self.document.config)
        except FormatError as exc:
            raise GameAssetError(exc.diagnostic.code, "Invalid MUSICUS! native UI labels") from exc

    def inspect(self, source, config):
        raw = self.raw(source, config)
        return ArchiveIndex(self.codec_id, (ArchiveMember(KEY, MEMBER, BODY),), sha256(raw).digest())

    def _current(self, source, index, config):
        raw = self.raw(source, config)
        expected = ArchiveIndex(self.codec_id, (ArchiveMember(KEY, MEMBER, BODY),), sha256(raw).digest())
        if type(index) is not ArchiveIndex or index != expected or index.state != expected.state:
            raise GameAssetError("snapshot", "MUSICUS! UI archive changed during processing")
        return raw

    def read_member(self, source, index, member_key, output, config):
        if member_key != KEY or aliases(source, output):
            raise GameAssetError("member", "Read the exact MUSICUS! UI resource into an independent stream")
        raw = self._current(source, index, config)
        write(output, raw[OFFSET:OFFSET + BODY])
        self._current(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        original = self._current(source, index, config)
        if (not isinstance(replacements, Mapping) or set(replacements) - {KEY}
                or size(output) or aliases(source, output)):
            raise GameAssetError("stream", "Rebuild the MUSICUS! UI resource into an independent empty stream")
        updated = original
        if KEY in replacements:
            replacement = replacements[KEY]
            if size(replacement) != BODY or aliases(source, replacement) or aliases(output, replacement):
                raise GameAssetError("stream", "Retain the MUSICUS! UI resource length in an independent stream")
            body = read(replacement, 0, BODY)
            self._validate_labels(body)
            updated = original[:OFFSET] + body + original[OFFSET + BODY:]
        self._current(source, index, config)
        write(output, updated)
