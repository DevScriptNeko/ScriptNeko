# SPDX-License-Identifier: GPL-3.0-only
"""HuneX PC CTD records. Physical line numbers are native references."""
from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit
from .lenzu import MAX_TEXT, expand, pack

CONFIG = {"variant": "lenzu-ctd-crlf-v1", "source_language": "ja"}
_CONTROL = re.compile(r"@p-?[0-9]+/|@o|@_|\^|\[(?:swel|eywz|ansz|ingz|onpu)\]|"
                      r"<[^<>|@\^{}\[\]]+\|[^<>|@\^{}\[\]]+>|[<>|@{}\[\]]")
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff]")


def _controls(value):
    # A ruby pair is a single control with two editable, nonempty fields.
    return tuple("<|>" if tag.startswith("<") and tag.endswith(">") else tag
                 for tag in _CONTROL.findall(value))


def _read(raw):
    try:
        text = expand(raw).decode("utf-8", "strict")
    except UnicodeError as exc:
        raise FormatError("encoding", "CTD requires UTF-8") from exc
    if not text.endswith("\r\n") or text.count("\r\n") > 100000:
        raise FormatError("structure", "CTD requires bounded CRLF records")
    lines = text[:-2].split("\r\n")
    if any(len(line) > 4096 or _UNSAFE.search(line) for line in lines):
        raise FormatError("structure", "Invalid CTD line or control")
    return lines


def _units(lines):
    return tuple(Unit(f"ctd-{i:06}", line.strip(), order=i)
                 for i, line in enumerate(lines) if line.strip())


class CtdScript:
    api_version = 1
    format_id = "vn_hunex:ctd"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError("config", "Expected the Japanese CTD stream variant")

    def parse(self, raw, config):
        self.validate_config(config)
        lines = _read(raw)
        return Document(self.format_id, raw, _units(lines), len(lines))

    def render(self, document, translations, config):
        self.validate_config(config)
        lines = _read(document.raw)
        units = _units(lines)
        if (document.format_id != self.format_id or document.units != units or document.state != len(lines)
                or not isinstance(translations, Mapping) or set(translations) - {u.key for u in units}):
            raise FormatError("structure", "CTD source or slot mismatch")
        size = sum(len(line.encode()) + 2 for line in lines)
        changed = False
        for unit in units:
            value = translations.get(unit.key, unit.source)
            if value == unit.source:
                continue
            line = lines[unit.order]
            left = len(line) - len(line.lstrip())
            if (type(value) is not str or not value or value.strip() != value
                    or len(value) + len(line) - len(unit.source) > 4096 or _UNSAFE.search(value)
                    or _controls(unit.source) != _controls(value)):
                raise FormatError("syntax", "Keep line boundaries and CTD controls intact", unit.key)
            try:
                size += len(value.encode()) - len(unit.source.encode())
            except UnicodeError as exc:
                raise FormatError("encoding", "Invalid CTD replacement") from exc
            if size > MAX_TEXT:
                raise FormatError("limit", "CTD size limit exceeded")
            lines[unit.order] = line[:left] + value + line[left + len(unit.source):]
            changed = True
        if not changed:
            return document.raw
        return pack(("\r\n".join(lines) + "\r\n").encode("utf-8"))
