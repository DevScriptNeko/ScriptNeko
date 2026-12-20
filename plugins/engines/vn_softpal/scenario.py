# SPDX-License-Identifier: GPL-3.0-only
"""Bounded inert Sv20 operands and a native text-table append writer."""
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
import re
import struct

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_softpal:sv20-dialogue'
VARIANT = 'sv20-plain-text-list-literal-calls-v1'
BUNDLE = struct.Struct('<8sIII')
SIGNATURE = b'SNSV20\0\x01'
NATIVE_NAMES = ('SCRIPT.SRC', 'TEXT.DAT', 'POINT.DAT')
MEMBER_KEY = 'script-table'
MEMBER_NAME = 'dialogue/softpal.sv20'
MAX_BYTES = 16 * 1024**2
MAX_RECORDS = 70000
U32 = struct.Struct('<I')
TEXT_MARKER = b'_TEXT_LIST__'
POINT_MARKER = b'_POINT_LIST_****'
SENTINEL = 0xFFFFFFFF
UNNAMED = (0x0FFFFFFF, SENTINEL)
PUSH, SYSCALL = 0x1F, 0x17
MESSAGE_CALLS = (0x20002, 0x2000F, 0x20010, 0x20011, 0x20012, 0x20013)
CHOICE_CALL = 0x60002
# Operand counts for the reviewed Sv20 instruction subset. The decoder never
# follows branches, evaluates the bytecode or loads executable code.
OPERANDS = dict.fromkeys((0x15, 0x16, 0x18, 0x19), 0)
OPERANDS.update(dict.fromkeys((0x09, 0x0B, 0x14, 0x1D, 0x1E, PUSH, 0x20, 0x21), 1))
OPERANDS.update(dict.fromkeys((0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x0A,
    0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, SYSCALL, 0x1A, 0x1B, 0x1C), 2))
_CONTROLS = re.compile(r'<[^<>]{1,128}>|%[A-Za-z0-9_]*|[<>\x00-\x1f\x7f]')


def pack_parts(parts):
    lengths = tuple(map(len, parts))
    if not all(lengths) or sum(lengths) + BUNDLE.size > MAX_BYTES:
        raise FormatError('limit', 'Softpal scenario bundle exceeds its bounds')
    return BUNDLE.pack(SIGNATURE, *lengths) + b''.join(parts)


def unpack_parts(raw):
    if type(raw) is not bytes or not BUNDLE.size <= len(raw) <= MAX_BYTES:
        raise FormatError('limit', 'Softpal scenario bundle exceeds its bounds')
    magic, script, text, points = BUNDLE.unpack_from(raw)
    if magic != SIGNATURE or not all((script, text, points)) or BUNDLE.size + script + text + points != len(raw):
        raise FormatError('signature', 'Invalid Softpal scenario bundle')
    cut1 = BUNDLE.size + script
    cut2 = cut1 + text
    return raw[BUNDLE.size:cut1], raw[cut1:cut2], raw[cut2:]


def decode_text(raw):
    for encoding in ('utf-8', 'cp932'):
        try:
            text = raw.decode(encoding)
            if text.encode(encoding) == raw:
                return text, encoding
        except UnicodeError:
            pass
    return None, None


def text_records(raw):
    if not raw.startswith(TEXT_MARKER) or len(raw) < 16:
        raise FormatError('signature', 'Only the plain Softpal text table is supported')
    count, = U32.unpack_from(raw, 12)
    if not 1 <= count <= MAX_RECORDS:
        raise FormatError('limit', 'Softpal text-table count exceeds its bounds')
    position = 16
    result = {}
    for ordinal in range(count):
        if position + 4 >= len(raw) or U32.unpack_from(raw, position)[0] != ordinal:
            raise FormatError('structure', 'Softpal text table has a nonsequential ID')
        stop = raw.find(b'\0', position + 4, min(position + 4096, len(raw)))
        if stop < 0:
            raise FormatError('structure', 'Softpal text record lacks its bounded terminator')
        result[position] = decode_text(raw[position + 4:stop])
        position = stop + 1
    if position != len(raw):
        raise FormatError('structure', 'Unexpected bytes after the Softpal text table')
    return result


def point_offsets(raw):
    if not raw.startswith(POINT_MARKER) or (len(raw) - 16) % 4 or len(raw) > 256 * 1024:
        raise FormatError('signature', 'Only the plain Softpal point table is supported')
    return {value + 12 for value, in U32.iter_unpack(raw[16:]) if value != SENTINEL}


def literal_sites(code, records, points):
    if not code.startswith(b'Sv20') or len(code) < 12:
        raise FormatError('signature', 'Only the qualified Sv20 instruction format is supported')
    position = 12
    pending_points = set(points)
    previous = deque(maxlen=3)
    while position < len(code):
        if position + 4 > len(code):
            raise FormatError('structure', 'Truncated Softpal instruction word')
        word, = U32.unpack_from(code, position)
        opcode = word & 0xFFFF
        count = OPERANDS.get(opcode)
        if word >> 16 != 1 or count is None or position + (count + 1) * 4 > len(code):
            raise FormatError('structure', 'Unknown or truncated Sv20 instruction')
        pending_points.discard(position)
        operand = U32.unpack_from(code, position + 4)[0] if count else None
        if opcode == SYSCALL and position not in points:
            stack = tuple(previous)
            if operand in MESSAGE_CALLS and len(stack) == 3 and all(row[1] == PUSH for row in stack):
                if stack[1][0] not in points and stack[2][0] not in points:
                    address, actor = stack[0][2], stack[1][2]
                    if address in records and (actor in records or actor in UNNAMED):
                        yield stack[0][0] + 4, address, actor
            elif operand == CHOICE_CALL and stack and stack[-1][1] == PUSH and stack[-1][2] in records:
                yield stack[-1][0] + 4, stack[-1][2], SENTINEL
        previous.append((position, opcode, operand))
        position += (count + 1) * 4
    if pending_points:
        raise FormatError('structure', 'Softpal point table does not reference instruction boundaries')


@dataclass(frozen=True)
class Site:
    operand: int
    encoding: str
    source: str
    speaker: str | None


class SoftpalDialogue:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the qualified plain Sv20 variant')

    def parse(self, raw, config):
        self.validate_config(config)
        code, text, points = unpack_parts(raw)
        records = text_records(text)
        sites, units = [], []
        for operand, address, actor in literal_sites(code, records, point_offsets(points)):
            source, encoding = records[address]
            speaker, _ = records.get(actor, (None, None))
            if not source or not source.strip() or actor in records and speaker is None:
                continue
            site = Site(operand, encoding, source, speaker or None)
            sites.append(site)
            units.append(Unit(f'call-{operand:08x}', source, speaker=site.speaker, order=len(units)))
        return Document(self.format_id, raw, tuple(units), tuple(sites))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected a Softpal document and a translation mapping')
        if not translations:
            return document.raw
        baseline = self.parse(document.raw, config)
        if document.units != baseline.units:
            raise FormatError('conflict', 'Softpal document differs from the original projection')
        known = {u.key: site for u, site in zip(baseline.units, baseline.state)}
        if not set(translations) <= known.keys():
            raise FormatError('key', 'Unknown Softpal translation key')
        code, text, points = unpack_parts(document.raw)
        new_code, new_text = bytearray(code), bytearray(text)
        ordinal, = U32.unpack_from(text, 12)
        for key, site in known.items():
            if key not in translations or translations[key] == site.source:
                continue
            translated = translations[key]
            if (type(translated) is not str or not translated.strip() or len(translated) > 4090
                    or _CONTROLS.findall(translated) != _CONTROLS.findall(site.source)):
                raise FormatError('controls', 'Keep the original Softpal controls and a nonempty line', key)
            try:
                encoded = translated.encode(site.encoding)
            except UnicodeError as error:
                raise FormatError('encoding', 'Translation cannot use this record’s native character encoding', key) from error
            if (len(encoded) > 4090 or b'\0' in encoded or decode_text(encoded)[0] != translated
                    or ordinal >= MAX_RECORDS or len(new_text) + len(encoded) + 5 + len(code) + len(points) + BUNDLE.size > MAX_BYTES):
                raise FormatError('limit', 'Softpal replacement exceeds its record or document bounds', key)
            U32.pack_into(new_code, site.operand, len(new_text))
            new_text.extend(U32.pack(ordinal) + encoded + b'\0')
            ordinal += 1
        U32.pack_into(new_text, 12, ordinal)
        return pack_parts((bytes(new_code), bytes(new_text), points))
