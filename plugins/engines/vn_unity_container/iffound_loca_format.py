# SPDX-License-Identifier: GPL-3.0-only
"""Bounded English LocaData format for one explicitly selected build."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit
from .iffound_loca_policy import analyze, parse as read_object, plain, render as render_object, replace_segments

ID = "vn_unity_container:iffound-loca-en"
VARIANT = "unity-2019-3-locadata-en-v1"
MAX_ITEMS = 10000


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True, slots=True)
class Snapshot:
    digest: bytes
    object_snapshot: object


class IfFoundLoca:
    api_version = 1
    format_id = ID
    version = "1.0.0"

    @staticmethod
    def config(config):
        if not isinstance(config, Mapping):
            fail("config", "Explicit LocaData format configuration is required")
        try:
            keys = tuple(config)
            value = config["variant"]
            if keys != ("variant",) or type(value) is not str or value != VARIANT or tuple(config) != keys or config["variant"] != value:
                fail("config", "Select the exact English LocaData variant")
        except (KeyError, RuntimeError, TypeError) as error:
            raise FormatError("config", "Format configuration changed during capture") from error

    def validate_config(self, config):
        self.config(config)

    def parse(self, raw, config):
        self.config(config)
        try:
            obj = read_object(raw)
        except (ValueError, TypeError, OverflowError) as error:
            raise FormatError("format", "Unsupported English LocaData object") from error
        units = []
        for key, _, _, source in self.selected(obj):
            units.append(Unit(key, source, order=len(units)))
        units = tuple(units)
        self.config(config)
        return Document(self.format_id, raw, units, Snapshot(sha256(raw).digest(), obj))

    @staticmethod
    def selected(obj):
        for row_index, row in enumerate(obj.rows):
            layout = analyze(row.text)
            if layout is None:
                continue
            kind, lines = layout
            for segment_index, (_, core, _, _) in enumerate(lines):
                if core is not None:
                    key = f"line-{row_index:05d}"
                    if kind == "multi":
                        key += f"-part-{segment_index:04d}"
                    yield key, row_index, segment_index, core

    def render(self, document, translations, config):
        self.config(config)
        if type(document) is not Document or type(document.raw) is not bytes:
            fail("snapshot", "Expected an exact parsed LocaData snapshot")
        current = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.api_version != 1
                or type(document.state) is not Snapshot or document.state != current.state
                or document.units != current.units or document.diagnostics != current.diagnostics):
            fail("snapshot", "LocaData snapshot changed")
        if not isinstance(translations, Mapping) or len(translations) > MAX_ITEMS:
            fail("contract", "Translations must be a bounded mapping")
        allowed = {unit.key for unit in current.units}
        captured = {}
        try:
            for key in translations:
                if type(key) is not str or key not in allowed or key in captured:
                    fail("unknown_key", "Unknown or duplicated English line")
                value = translations[key]
                if not plain(value):
                    fail("unsafe_text", "Text contains unsupported controls or edge whitespace")
                captured[key] = value
            if len(captured) != len(translations):
                fail("contract", "Translation mapping changed during capture")
        except (KeyError, RuntimeError, TypeError) as error:
            raise FormatError("contract", "Translation mapping changed during capture") from error
        fresh = self.parse(document.raw, config)
        if (document.state != fresh.state or document.units != fresh.units
                or document.diagnostics != fresh.diagnostics or document.format_id != self.format_id
                or document.api_version != 1):
            fail("snapshot", "LocaData source changed during capture")
        try:
            obj = current.state.object_snapshot
            selected = {key: (row_index, segment_index) for key, row_index, segment_index, _ in self.selected(obj)}
            groups = {}
            for key, value in captured.items():
                row_index, segment_index = selected[key]
                groups.setdefault(row_index, {})[segment_index] = value
            replacements = {index: replace_segments(obj.rows[index].text, changes)
                            for index, changes in groups.items()}
            output = render_object(obj, replacements)
        except (ValueError, OverflowError) as error:
            raise FormatError("format", "Edited LocaData is not representable") from error
        self.config(config)
        return output
