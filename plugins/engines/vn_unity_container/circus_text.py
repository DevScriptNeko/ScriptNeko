# SPDX-License-Identifier: GPL-3.0-only
"""Literal English message calls from the CircusScr1.0 Unity TextAsset."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
import struct

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_unity_container:circus-scr-en'
VARIANT = 'circus-scr-1-literal-message-calls-v1'
SIGNATURE = b'CircusScr1.0'
MAXIMUM = 8 * 1024**2
MAX_TABLE = 100000
CALL = (4, 0x20079)
CONTROL = re.compile(r'<[^<>\r\n]{1,160}>|\{[^{}\r\n]{1,160}\}|[\r\n\t\x00-\x1f\x7f]|\\[A-Za-z0-9]+|\|')
U32 = struct.Struct('<I')
CMD = struct.Struct('<II')


@dataclass(frozen=True)
class TextAsset:
    prefix: bytes
    payload: bytes


@dataclass(frozen=True)
class Script:
    commands: tuple[tuple[int, int], ...]
    strings: tuple[str, ...]
    end: int


def fail(code, message, location=''):
    raise FormatError(code, message, location)


def textasset(raw):
    if type(raw) is not bytes or not 16 <= len(raw) <= MAXIMUM:
        fail('extent', 'Circus TextAsset requires bounded immutable bytes')
    name_size, = U32.unpack_from(raw)
    content = (4 + name_size + 3) & ~3
    if not 1 <= name_size <= 192 or content + 8 > len(raw) or any(raw[4 + name_size:content]):
        fail('variant', 'Invalid Circus TextAsset native name extent')
    name = raw[4:4 + name_size]
    if not re.fullmatch(rb'[A-Za-z0-9_.-]+', name):
        fail('variant', 'Expected an explicit Circus TextAsset script name')
    count, = U32.unpack_from(raw, content)
    end = content + 4 + count
    if not 21 <= count <= MAXIMUM or end + (-end) % 4 + 4 != len(raw) or any(raw[end:]):
        fail('variant', 'Circus TextAsset payload or path suffix differs from the native extent')
    return TextAsset(raw[:content], raw[content + 4:end])


def native_textasset(asset, payload):
    if len(payload) + len(asset.prefix) + 11 > MAXIMUM:
        fail('limit', 'Circus replacement TextAsset exceeds its byte budget')
    return asset.prefix + U32.pack(len(payload)) + payload + bytes((-len(payload)) % 4 + 4)


def string_length(raw, cursor):
    number = 0
    for shift in range(0, 28, 7):
        if cursor >= len(raw):
            fail('variant', 'Truncated Circus UTF-8 string length')
        value = raw[cursor]
        cursor += 1
        number |= (value & 127) << shift
        if value < 128:
            if number > MAXIMUM or (not value and shift):
                fail('variant', 'Noncanonical Circus UTF-8 string length')
            return number, cursor
    fail('limit', 'Circus UTF-8 string length exceeds its byte budget')


def pack_string(value):
    text = value.encode('utf-8')
    length = len(text)
    prefix = bytearray()
    while length > 127:
        prefix.append((length & 127) | 128)
        length >>= 7
    prefix.append(length)
    return bytes(prefix) + text


def parse_payload(raw):
    if len(raw) < 21 or not raw.startswith(SIGNATURE):
        fail('variant', 'Expected an unprotected CircusScr1.0 command stream')
    count, = U32.unpack_from(raw, 12)
    cursor = 16 + count * CMD.size
    if not 1 <= count <= MAX_TABLE or cursor + 5 > len(raw):
        fail('extent', 'Invalid Circus command count')
    commands = tuple(CMD.iter_unpack(raw[16:cursor]))
    count, = U32.unpack_from(raw, cursor)
    cursor += 4
    if not 1 <= count <= MAX_TABLE:
        fail('extent', 'Invalid Circus string table count')
    strings = []
    try:
        for _ in range(count):
            length, cursor = string_length(raw, cursor)
            end = cursor + length
            if end >= len(raw):
                fail('extent', 'Circus UTF-8 literal extends outside its string table')
            strings.append(raw[cursor:end].decode('utf-8'))
            cursor = end
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid Circus UTF-8 script literal') from error
    if len(raw) - cursor < 5:
        fail('variant', 'Circus compiled script lacks its opaque footer')
    return Script(commands, tuple(strings), cursor)


def messages(script, *, additional_output=False):
    operations, strings = script.commands, script.strings
    for ordinal in range(5, len(operations)):
        if operations[ordinal] != CALL:
            continue
        head, speaker, literal_type, text, text_type = operations[ordinal - 5:ordinal]
        allowed_head = head == (4, 69) or (additional_output and head == (4, 0x400a4))
        if not allowed_head or speaker[0] != 0 or text[0] != 0 or literal_type != (3, 1) or text_type != (3, 1):
            continue
        if speaker[1] >= len(strings) or text[1] >= len(strings):
            fail('variant', 'Circus literal message operand exceeds its string table')
        name, value = strings[speaker[1]].strip(), strings[text[1]]
        if value.strip():
            if len(name) > 160 or any(ord(c) < 32 or ord(c) == 127 for c in name):
                fail('speaker', 'Circus authored speaker field contains unsupported metadata')
            yield ordinal, name or None, value


class CircusMessageCodec:
    api_version, version, format_id = 1, '1.0.0', FORMAT
    variant = VARIANT
    additional_output = False

    @classmethod
    def validate_config(cls, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': cls.variant}:
            fail('config', 'Select the exact CircusScr1.0 English message layout')

    def parse(self, raw, config):
        self.validate_config(config)
        script = parse_payload(textasset(raw).payload)
        units = tuple(Unit(f'call-{ordinal:06d}', text, speaker=speaker, order=i)
                      for i, (ordinal, speaker, text) in enumerate(
                          messages(script, additional_output=self.additional_output)))
        return Document(self.format_id, raw, units, None)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            fail('contract', 'Expected an original CircusScr document and a translation mapping')
        original = self.parse(document.raw, config)
        if original.units != document.units:
            fail('conflict', 'Circus native message identities changed')
        units = {u.key: u for u in original.units}
        if not set(translations) <= units.keys():
            fail('key', 'Unknown Circus native message call')
        edits = []
        for key, value in sorted(translations.items()):
            source = units[key].source
            if source == value:
                continue
            if (type(value) is not str or not value.strip() or len(value) > 40000 or '\x00' in value
                    or CONTROL.findall(value) != CONTROL.findall(source)):
                fail('controls', 'Preserve the original Circus formatting controls and a nonempty message', key)
            try:
                edits.append((int(key[5:]), pack_string(value)))
            except UnicodeError as error:
                raise FormatError('encoding', 'Circus replacement must be valid UTF-8', key) from error
        if not edits:
            return document.raw
        asset = textasset(document.raw)
        script = parse_payload(asset.payload)
        head = bytearray(asset.payload[:script.end])
        old_count = len(script.strings)
        new_count = old_count + len(edits)
        if new_count > MAX_TABLE:
            fail('limit', 'Circus translation exceeds the bounded string table')
        U32.pack_into(head, 16 + len(script.commands) * CMD.size, new_count)
        for index, (ordinal, encoded) in enumerate(edits, old_count):
            U32.pack_into(head, 16 + (ordinal - 2) * CMD.size + 4, index)
            head.extend(encoded)
        return native_textasset(asset, bytes(head) + asset.payload[script.end:])


class CircusOutputMessageCodec(CircusMessageCodec):
    format_id = 'vn_unity_container:circus-scr-output-en'
    variant = 'circus-scr-1-output-message-calls-v1'
    additional_output = True
