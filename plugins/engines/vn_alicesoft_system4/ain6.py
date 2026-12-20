# SPDX-License-Identifier: GPL-3.0-only
"""Explicit AI2/zlib AIN6 MSG1 table, preserving all other script bytes."""
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType
from hashlib import sha256
import re
import struct
import zlib

from scriptneko.sdk import Document, FormatError, GameAssetError, Unit

from .ain_speakers import actors
from .zlib_stream import expand

FORMAT = 'vn_alicesoft_system4:ain6-msg1'
VARIANT = 'ai2-v6-msg1-exact-speaker-calls-v1'
HEADER = struct.Struct('<8sII')
LIMIT = 32 * 1024**2
MAX_MESSAGES = 100_000
MAX_MESSAGE = 65_536
FIELDS = {'variant', 'message_offset', 'prefix_sha256', 'tail_sha256',
          'speaker_functions', 'voice_function', 'string_offset', 'switch_offset'}
HEX = re.compile(r'[0-9a-f]{64}\Z')
CONTROLS = re.compile(r'[\x00-\x1f\x7f<>\[\]{}\\%$@]')


@dataclass(frozen=True)
class Parsed:
    source_hash: bytes
    text_spans: tuple


def config(value):
    if not isinstance(value, Mapping):
        raise FormatError('config', 'Expected exact AIN6 message configuration')
    cfg = dict(value)
    if set(cfg) != FIELDS or cfg['variant'] != VARIANT:
        raise FormatError('config', 'Expected exact AIN6 message configuration')
    if any(type(cfg[key]) is not str or HEX.fullmatch(cfg[key]) is None
           for key in ('prefix_sha256', 'tail_sha256')):
        raise FormatError('config', 'AIN6 preserves exact non-message section hashes')
    if any(type(cfg[key]) is not int or not 0 <= cfg[key] <= LIMIT
           for key in ('message_offset', 'voice_function', 'string_offset', 'switch_offset')):
        raise FormatError('config', 'AIN6 requires bounded explicit native offsets')
    functions = cfg['speaker_functions']
    if (type(functions) not in (list, tuple) or not 1 <= len(functions) <= 32
            or any(type(item) is not int or not 0 <= item < MAX_MESSAGES for item in functions)
            or len(set(functions)) != len(functions)):
        raise FormatError('config', 'AIN6 requires explicit literal speaker function indices')
    cfg['speaker_functions'] = tuple(functions)
    return cfg


def literal(text):
    return (type(text) is str and 0 < len(text) <= MAX_MESSAGE
            and bool(text.strip()) and CONTROLS.search(text) is None)


def plain(raw):
    if type(raw) is not bytes or not HEADER.size < len(raw) <= LIMIT:
        raise FormatError('limit', 'AIN6 source exceeds its compressed byte limit')
    magic, total, packed = HEADER.unpack_from(raw)
    if magic != b'AI2\0\0\0\0\0' or packed != len(raw) - HEADER.size:
        raise FormatError('variant', 'Expected exact plain AI2/zlib AIN container')
    try:
        body = expand(raw[HEADER.size:], total, LIMIT)
    except GameAssetError as error:
        raise FormatError(error.code, str(error)) from error
    if body[:8] != b'VERS\x06\0\0\0':
        raise FormatError('variant', 'Expected exact native AIN version 6')
    return body


@lru_cache(maxsize=1)
def speaker_metadata(prefix, tail, cfg, count):
    return MappingProxyType(actors(prefix, tail, dict(cfg), count))


def message_spans(raw, cfg):
    body = plain(raw)
    offset = cfg['message_offset']
    if not 8 <= offset <= len(body) - 16 or body[offset:offset + 4] != b'MSG1':
        raise FormatError('layout', 'Missing pinned AIN6 message table')
    count, = struct.unpack_from('<I', body, offset + 4)
    if not 1 <= count <= MAX_MESSAGES:
        raise FormatError('limit', 'AIN6 message count exceeds its bound')
    cursor = offset + 12
    prefix = body[:cursor]
    if sha256(prefix).hexdigest() != cfg['prefix_sha256']:
        raise FormatError('snapshot', 'AIN6 message prefix, code or framing changed')
    messages = []
    for number in range(count):
        if cursor + 4 > len(body):
            raise FormatError('layout', 'Truncated AIN6 message length')
        size, = struct.unpack_from('<I', body, cursor)
        first = cursor + 4
        end = first + size
        if size > MAX_MESSAGE or end > len(body):
            raise FormatError('layout', 'AIN6 message byte span exceeds its bound')
        wire = body[first:end]
        if wire:
            decoded = bytes((byte - i - 0x60) & 255 for i, byte in enumerate(wire))
            try:
                text = decoded.decode('cp932', errors='strict')
            except UnicodeError:
                text = None
            if literal(text):
                messages.append((number, cursor, end, text))
        cursor = end
    tail = body[cursor:]
    if not tail.startswith(b'MAIN') or sha256(tail).hexdigest() != cfg['tail_sha256']:
        raise FormatError('snapshot', 'AIN6 non-message trailer changed')
    speakers = speaker_metadata(prefix, tail, tuple(sorted(cfg.items())), count)
    return body, messages, speakers


class Ain6Messages:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, value):
        config(value)

    def parse(self, raw, value):
        cfg = config(value)
        _, rows, speakers = message_spans(raw, cfg)
        units = tuple(Unit(f'msg-{number:06d}', text, speaker=speakers.get(number), order=i)
                      for i, (number, _, _, text) in enumerate(rows))
        spans = tuple((first, end) for _, first, end, _ in rows)
        return Document(FORMAT, raw, units, Parsed(sha256(raw).digest(), spans))

    def render(self, document, replacements, value):
        cfg = config(value)
        if type(document) is not Document or not isinstance(replacements, Mapping):
            raise FormatError('snapshot', 'Expected the original AIN6 document and a replacement mapping')
        raw = document.raw
        changes = {}
        for key, text in replacements.items():
            if type(key) is not str or key in changes or len(changes) >= MAX_MESSAGES:
                raise FormatError('mapping', 'AIN6 replacement keys must be unique and bounded')
            changes[key] = text
        baseline = self.parse(raw, cfg)
        if document.raw is not raw or document != baseline or type(document.state) is not Parsed or document.state != baseline.state:
            raise FormatError('snapshot', 'AIN6 message snapshot changed')
        known = {u.key: u.source for u in baseline.units}
        if any(type(key) is not str or key not in known or not literal(text) for key, text in changes.items()):
            raise FormatError('literal', 'AIN6 accepts only known plain message replacements')
        changed = {key: text for key, text in changes.items() if text != known[key]}
        if not changed:
            return raw
        body = plain(raw)
        result = bytearray()
        cursor = 0
        for u, (start, end) in zip(baseline.units, baseline.state.text_spans, strict=True):
            if u.key not in changed:
                continue
            try:
                native = changed[u.key].encode('cp932', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'AIN6 replacement is not representable in CP932') from error
            if len(native) > MAX_MESSAGE or len(result) + start - cursor + len(native) + 4 > LIMIT:
                raise FormatError('limit', 'AIN6 rebuilt messages exceed their bound')
            result += body[cursor:start]
            result += struct.pack('<I', len(native))
            result += bytes((byte + i + 0x60) & 255 for i, byte in enumerate(native))
            cursor = end
        if len(result) + len(body) - cursor > LIMIT:
            raise FormatError('limit', 'AIN6 rebuilt script exceeds its expanded bound')
        result += body[cursor:]
        packed = zlib.compress(result, 9)
        candidate = HEADER.pack(b'AI2\0\0\0\0\0', len(result), len(packed)) + packed
        fresh = self.parse(candidate, cfg)
        expected = tuple((u.key, changed.get(u.key, u.source), u.speaker) for u in baseline.units)
        if tuple((u.key, u.source, u.speaker) for u in fresh.units) != expected:
            raise FormatError('integrity', 'AIN6 edited message or speaker projection changed unexpectedly')
        return candidate
