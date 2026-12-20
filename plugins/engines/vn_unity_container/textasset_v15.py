# SPDX-License-Identifier: GPL-3.0-only
"""Independent exact5.3.4f1 aligned TextAsset strings, including native path.

Field order and alignment are interface facts independently corroborated by
version-pinned primary dumps and MIT reader facts. No dump/schema/code is
vendored. Dump redistribution rights are not asserted. No game code executes.
"""
from dataclasses import dataclass
import struct

from scriptneko.sdk import FormatError

MAX_SCRIPT, MAX_OBJECT = 1024 * 1024, 2 * 1024 * 1024


def fail(code, message): raise FormatError(code, message)


@dataclass(frozen=True)
class NativeScript:
    prefix: bytes
    bom: bytes
    text: str
    suffix: bytes


class Reader:
    def __init__(self, raw): self.raw, self.pos = raw, 0
    def take(self, count):
        if type(count) is not int or not 0 <= count <= len(self.raw) - self.pos:
            fail('native_fields', 'TextAsset string exceeds its exact native object')
        value = self.raw[self.pos:self.pos + count]; self.pos += count; return value
    def count(self, maximum):
        value = struct.unpack('<i', self.take(4))[0]
        if not 0 <= value <= maximum: fail('limit', 'TextAsset string exceeds its explicit bound')
        return value
    def align(self):
        if any(self.take(-self.pos % 4)): fail('native_padding', 'Noncanonical TextAsset alignment remains opaque')
    def string(self, maximum):
        value = self.take(self.count(maximum)); self.align(); return value


def decode(raw):
    if type(raw) is not bytes or not 12 <= len(raw) <= MAX_OBJECT:
        fail('limit', 'TextAsset requires bounded immutable native bytes')
    reader = Reader(raw)
    name = reader.string(4096)
    try: name_text = name.decode('utf-8', 'strict')
    except UnicodeError as error: raise FormatError('encoding', 'TextAsset name is not strict UTF-8') from error
    if any(ord(char) < 32 for char in name_text): fail('native_fields', 'TextAsset name contains controls')
    count_offset = reader.pos
    script = reader.string(MAX_SCRIPT)
    path_begin = reader.pos; pathname = reader.string(4096)
    if pathname or reader.pos != len(raw):
        fail('native_fields', 'This exact TextAsset variant retains an empty native pathname and no unknown tail')
    bom = b'\xef\xbb\xbf' if script.startswith(b'\xef\xbb\xbf') else b''
    try: text = script[len(bom):].decode('utf-8', 'strict')
    except UnicodeError as error: raise FormatError('encoding', 'TextAsset script is not strict UTF-8') from error
    if any(ord(char) < 32 and char not in '\r\n\t' for char in text) or any(char in text for char in '\ufeff\x85\u2028\u2029'):
        fail('encoding', 'TextAsset script has unsupported controls or line delimiters')
    return NativeScript(raw[:count_offset], bom, text, raw[path_begin:])


def encode(state, text):
    if type(state) is not NativeScript or type(text) is not str:
        fail('native_fields', 'TextAsset render requires its exact immutable native state')
    try: script = state.bom + text.encode('utf-8', 'strict')
    except UnicodeError as error: raise FormatError('encoding', 'Edited TextAsset script is not valid Unicode') from error
    if len(script) > MAX_SCRIPT: fail('limit', 'Edited TextAsset script exceeds one MiB')
    result = state.prefix + struct.pack('<i', len(script)) + script
    result += bytes(-len(result) % 4) + state.suffix
    if len(result) > MAX_OBJECT: fail('limit', 'Edited TextAsset exceeds its native object bound')
    return result
