# SPDX-License-Identifier: GPL-3.0-only
"""Detached, build-pinned Japanese MES projection with numeric native speaker labels."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
from struct import pack_into

from scriptneko.sdk import Document, FormatError, Unit
from .japanese_codebook import TEXT_MAP, APPROVED_NATIVE_SPEAKERS
from .mes_inventory import SENTINEL, pin, scan


FORMAT = 'resource_ever17_japanese:japanese-mes'
CONFIG = {'variant': 'ever17-18121027-japanese-mes-ordinal-safe-v1'}
GLYPHS = 7424
MAX_MEMBER = 1024**2
HELD = re.compile('⟦JPMES:([A-F0-9]{4})⟧')
REVERSE = {char: ordinal for ordinal, char in TEXT_MAP.items()}


def alphabet():
    return TEXT_MAP, REVERSE


def encode(code):
    return (0x8000 + code).to_bytes(2, 'big')


def fail(code):
    raise FormatError(code, 'Unsupported or inconsistent Ever17 Japanese MES text')


@dataclass(frozen=True)
class Snapshot:
    digest: str


@dataclass(frozen=True)
class Span:
    row: int
    start: int
    stop: int
    held: tuple[int, ...]


def role_prefix(codes):
    if not codes:
        return None
    digest = sha256(b''.join(code.to_bytes(2, 'big') for code in codes)).hexdigest()
    if digest in APPROVED_NATIVE_SPEAKERS:
        return ''.join(TEXT_MAP[code] for code in codes)
    return 'MES-JA ' + '.'.join(f'{code:04X}' for code in codes)


def project(raw, checkpoint):
    try:
        rows, records = scan(raw)
    except (AssertionError, ValueError):
        fail('invalid_mes')
    known, _ = alphabet()
    units, spans = [], {}
    for row in records:
        checkpoint()
        speaker = role_prefix(row.name_codes())
        has_native_name = bool(row.tokens) and row.tokens[0][0] == 1
        modes = tuple(op for op, _ in row.tokens if op in (1, 2))
        if modes != ((1, 2) if has_native_name else ()):
            fail('unsupported_native_speaker')
        body = not has_native_name
        position, start = row.position, row.position
        glyphs, segment = [], 0
        for op, value in (*row.tokens, (255, b'')):
            if op is None:
                if not 0 <= value < GLYPHS:
                    fail('glyph_index_out_of_bounds')
                if not glyphs:
                    start = position
                glyphs.append(value)
                position += 2
                continue
            if body and glyphs and any(glyph in known for glyph in glyphs):
                key = f'mes-ja:{row.row_id}:{segment}'
                preview = ''.join(known.get(glyph, f'⟦JPMES:{glyph:04X}⟧') for glyph in glyphs)
                units.append(Unit(key, preview, speaker=speaker, order=len(units)))
                spans[key] = Span(row.row_id, start, position, tuple(glyph for glyph in glyphs if glyph not in known))
            if op == 2:
                body = True
            glyphs.clear()
            segment += 1
            position += 1 + len(value)
        if position != row.stop:
            fail('record_extent')
    return rows, records, tuple(units), spans


def encode_target(text, held):
    if not isinstance(text, str) or not text or len(text) > 16000:
        fail('target_length')
    anchors = tuple(HELD.finditer(text))
    if tuple(int(match.group(1), 16) for match in anchors) != held:
        fail('native_glyph_placeholder_changed')
    _, reverse = alphabet()

    def plain(start, stop):
        try:
            return b''.join(encode(reverse[letter]) for letter in text[start:stop])
        except KeyError:
            fail('glyph_not_available')

    parts, cursor = [], 0
    for match in anchors:
        parts.extend((plain(cursor, match.start()), encode(int(match.group(1), 16))))
        cursor = match.end()
    parts.append(plain(cursor, len(text)))
    return b''.join(parts)


class Ever17JapaneseMes:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.checkpoint = cancellation.check if cancellation else lambda: None

    def validate_config(self, config):
        if not isinstance(config, Mapping) or config != CONFIG:
            fail('explicit_ever17_locale_config_required')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_MEMBER:
            fail('member_limit')
        _, _, units, _ = project(raw, self.checkpoint)
        return Document(FORMAT, raw, units, Snapshot(pin(raw)))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or type(document.raw) is not bytes or len(document.raw) > MAX_MEMBER:
            fail('snapshot')
        raw = document.raw
        rows, records, units, spans = project(raw, self.checkpoint)
        expected = Document(FORMAT, raw, units, Snapshot(pin(raw)))
        if expected != document or expected.state != document.state or not isinstance(translations, Mapping):
            fail('snapshot')
        if len(translations) > len(units) or any(key not in spans for key in translations):
            fail('unknown_key')
        changes = defaultdict(list)
        for unit in units:
            self.checkpoint()
            target = translations.get(unit.key, unit.source)
            if target != unit.source:
                span = spans[unit.key]
                changes[span.row].append((span, encode_target(target, span.held)))
        if not changes:
            return raw
        start = 16 + len(rows) * 8
        result = bytearray(raw[:start])
        addresses = {}
        for row in records:
            self.checkpoint()
            addresses[row.row_id] = len(result) - start
            cursor = row.position
            for span, replacement in changes.get(row.row_id, ()):
                result.extend(raw[cursor:span.start])
                result.extend(replacement)
                cursor = span.stop
            result.extend(raw[cursor:row.stop])
            if len(result) > MAX_MEMBER:
                fail('rebuilt_member_limit')
        for index, (key, address) in enumerate(rows):
            if address != SENTINEL:
                pack_into('<I', result, 20 + index * 8, addresses[key])
        final = bytes(result)
        _, _, reread, _ = project(final, self.checkpoint)
        if len(units) != len(reread):
            fail('fresh_native_verification')
        if any((before.key, translations.get(before.key, before.source), before.speaker)
               != (after.key, after.source, after.speaker) for before, after in zip(units, reread, strict=True)):
            fail('fresh_native_verification')
        return final
