# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed native English managed tables and serialized UI initial labels."""

from dataclasses import dataclass
from struct import unpack_from
import re
from scriptneko.sdk import Document, Unit, FormatError
from .corpse_factory import string
from .corpse_factory_literals import (
    CorpseFactoryLiterals,
    Cell,
    Field,
    pieces,
    literal,
    fail,
)
from .simple_textasset import decode, encode
from .snapshot import same
from .opus_localization import TOKENS
import unicodedata
from .freeze import mapping, configuration

MANAGED_FORMAT = "vn_unity_container:please-happy-managed-text"
MANAGED_VARIANT = "please-happy-native-english-managed-text-v1"
INITIAL_FORMAT = "vn_unity_container:please-happy-initial-ui-text"
INITIAL_VARIANT = "please-happy-unity2021-initial-ui-text-v1"
TABLES = frozenset(
    ("CharacterNames", "CharacterNamesLegacyNonMihoKit", "DefaultUI", "Locales")
)
TAILS = {871: (0,), 2191: (408,), 2044: (516,)}


# ManagedTextRecord replaces exactly backslash+n with a line break. It does not
# consume the following word as part of an escape identifier.
MANAGED_TOKENS = re.compile(
    r"\$\{[^{}\r\n]{1,128}\}|"
    + TOKENS.pattern.replace(r"\\(?:[A-Za-z][A-Za-z0-9_]*|.)", r"\\n|\\.").replace(
        r"[@#^~|][A-Za-z_][A-Za-z0-9_]*", r"[@#^~|][A-Za-z_][A-Za-z0-9_-]*"
    )
)


def managed_pieces(value):
    if re.search(r"\\(?!n)", value):
        fail("literal", "Unknown native managed-text backslash spelling")
    at = 0
    result = []
    for token in MANAGED_TOKENS.finditer(value):
        if token.start() > at:
            result.append((at, token.start()))
        at = token.end()
    if at < len(value):
        result.append((at, len(value)))
    trimmed = []
    for a, b in result:
        while a < b and value[a].isspace():
            a += 1
        while b > a and value[b - 1].isspace():
            b -= 1
        if a < b and not any(
            unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
            for c in value[a:b]
        ):
            trimmed.append((a, b))
    return tuple(trimmed)


@dataclass(frozen=True)
class ManagedField:
    start: int
    end: int
    value: str
    parts: tuple
    keys: tuple


@dataclass(frozen=True)
class ManagedState:
    native: object
    fields: tuple


def managed_parse(raw):
    native = decode(raw)
    name, _ = string(raw, 0, 256)
    if name not in TABLES:
        fail("variant", "Select a reviewed native managed-text table")
    if any(c in native.text for c in ("\v", "\f", "\x85", "\u2028", "\u2029")):
        fail("literal", "Unknown native table line separators")
    fields, units = [], []
    offset = 0
    for line_no, physical in enumerate(native.text.splitlines(keepends=True)):
        line = physical.rstrip("\r\n")
        if len(line) > 65536:
            fail("limit", "Native managed-text line exceeds its bound")
        separator = line.find(": ")
        if not line.startswith(";") and separator > 0:
            key = line[:separator]
            value = line[separator + 2 :]
            if len(key) > 256 or any(ord(c) < 32 for c in key):
                fail("metadata", "Unknown native managed-text key")
            runs = managed_pieces(value)
            keys = []
            for ordinal, (a, b) in enumerate(runs):
                if not literal(value[a:b]):
                    fail("literal", "Unknown native UI literal")
                identity = f"managed-{line_no:04d}-run-{ordinal:03d}"
                keys.append(identity)
                units.append(Unit(identity, value[a:b], order=len(units)))
            if keys:
                fields.append(
                    ManagedField(
                        offset + separator + 2,
                        offset + len(line),
                        value,
                        runs,
                        tuple(keys),
                    )
                )
        offset += len(physical)
    return Document(
        MANAGED_FORMAT, raw, tuple(units), ManagedState(native, tuple(fields))
    )


class PleaseHappyManagedText:
    api_version = 1
    version = "1.0.0"
    format_id = MANAGED_FORMAT

    @staticmethod
    def validate_config(config):
        try:
            captured = configuration(config)
        except ValueError as e:
            raise FormatError("config", "Unstable native UI config") from e
        if dict(captured) != {"variant": MANAGED_VARIANT}:
            fail("config", "Select reviewed English native managed UI text")

    def parse(self, raw, config):
        self.validate_config(config)
        return managed_parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail("snapshot", "Expected original native managed UI document")
        baseline = managed_parse(document.raw)
        if not same(document, baseline):
            fail("snapshot", "Native UI document snapshot changed")
        try:
            targets = mapping(translations, 10000)
        except ValueError as e:
            raise FormatError("mapping", "Unstable native UI targets") from e
        known = {u.key: u.source for u in baseline.units}
        if any(k not in known or not literal(v) for k, v in targets.items()):
            fail("literal", "Only native UI literal runs may change")
        if all(v == known[k] for k, v in targets.items()):
            return document.raw
        result = []
        cursor = 0
        for field in baseline.state.fields:
            value = []
            at = 0
            for key, (a, b) in zip(field.keys, field.parts, strict=True):
                value.extend((field.value[at:a], targets.get(key, field.value[a:b])))
                at = b
            value.append(field.value[at:])
            result.extend(
                (baseline.state.native.text[cursor : field.start], "".join(value))
            )
            cursor = field.end
        result.append(baseline.state.native.text[cursor:])
        output = encode(baseline.state.native, "".join(result))
        fresh = managed_parse(output)
        if [(u.key, u.source) for u in fresh.units] != [
            (u.key, targets.get(u.key, u.source)) for u in baseline.units
        ]:
            fail("integrity", "Native UI keys or literal identities changed")
        if not same(document, baseline):
            fail("snapshot", "Native UI snapshot changed during target capture")
        return output


def initial_parse(raw):
    if type(raw) is not bytes or not 88 <= len(raw) <= 262144:
        fail("limit", "Expected a bounded native initial UI text object")
    file_id, script_id = unpack_from("<iq", raw, 16)
    if (
        raw[12:16] not in (bytes(4), b"\1\0\0\0")
        or file_id != 1
        or script_id not in TAILS
    ):
        fail("variant", "Select a reviewed native UI Text/TMP script reference")
    _, at = string(raw, 28, 256)
    if (
        at + 56 > len(raw)
        or unpack_from("<I", raw, at + 28)[0] not in (0, 1)
        or unpack_from("<I", raw, at + 48)[0] not in (0, 1)
        or unpack_from("<I", raw, at + 52)[0] != 0
    ):
        fail("variant", "Unknown Graphic fields or nonempty native cull event")
    at += 56
    if script_id == 871:
        at += 56
    start = at
    value, at = string(raw, at, 262144)
    if len(raw) - at not in TAILS[script_id]:
        fail("variant", "Unknown reviewed native UI suffix extent")
    runs = managed_pieces(value)
    keys = []
    units = []
    for ordinal, (a, b) in enumerate(runs):
        if not literal(value[a:b]):
            fail("literal", "Unknown scalar in initial native UI text")
        identity = f"initial-ui-run-{ordinal:03d}"
        keys.append(identity)
        units.append(Unit(identity, value[a:b], order=ordinal))
    return Document(
        INITIAL_FORMAT,
        raw,
        tuple(units),
        (Field(Cell(start, at, value), runs, tuple(keys)),) if keys else (),
    )


class PleaseHappyInitialText(CorpseFactoryLiterals):
    format_id = INITIAL_FORMAT
    variant = INITIAL_VARIANT
    _parse = staticmethod(initial_parse)
