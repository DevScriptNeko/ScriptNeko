"""Bounded UTF-8 Unity TextAsset body with two aligned byte fields.

The caller must pin and verify the enclosing serialized object and version.
No Unity assemblies, scripts or untrusted serializers are executed.
SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import struct
from scriptneko.sdk import FormatError

MAX_NAME, MAX_SCRIPT, MAX_OBJECT = 4096, 1024 * 1024, 2 * 1024 * 1024


@dataclass(frozen=True)
class NativeText:
    raw: bytes
    prefix: bytes
    bom: bytes
    text: str


def decode(raw, *, max_script=MAX_SCRIPT):
    if type(max_script) is not int or not MAX_SCRIPT <= max_script <= 4 * MAX_SCRIPT:
        raise FormatError('limit', 'Invalid explicit TextAsset byte budget')
    if type(raw) is not bytes or not 8 <= len(raw) <= max_script + MAX_NAME + 8:
        raise FormatError('limit', 'TextAsset requires bounded immutable native bytes')
    offset = 0
    def field(maximum):
        nonlocal offset
        if len(raw) - offset < 4: raise FormatError('native_fields', 'Truncated field length')
        size = struct.unpack_from('<i', raw, offset)[0]
        offset += 4
        if not 0 <= size <= maximum or size > len(raw) - offset:
            raise FormatError('native_fields', 'Field length exceeds native bounds')
        result = raw[offset:offset + size]
        offset += size
        pad = (-offset) % 4
        if pad > len(raw) - offset or any(raw[offset:offset + pad]):
            raise FormatError('native_fields', 'Unknown field padding')
        offset += pad
        return result
    try:
        name = field(MAX_NAME).decode('utf8', 'strict')
        if any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise FormatError('native_fields', 'Invalid TextAsset name')
        prefix = raw[:offset]
        body = field(max_script)
        if offset != len(raw): raise FormatError('native_fields', 'Unknown trailing native data')
        bom = b'\xef\xbb\xbf' if body.startswith(b'\xef\xbb\xbf') else b''
        text = body[len(bom):].decode('utf8', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'TextAsset fields require UTF-8') from error
    return NativeText(raw, prefix, bom, text)


def encode(original, text, *, max_script=MAX_SCRIPT):
    if type(original) is not NativeText or type(text) is not str:
        raise FormatError('snapshot', 'Expected native TextAsset and text')
    fresh = decode(original.raw, max_script=max_script)
    if original != fresh: raise FormatError('snapshot', 'Native TextAsset changed')
    if text == fresh.text: return fresh.raw
    try: body = fresh.bom + text.encode('utf8', 'strict')
    except UnicodeError as error: raise FormatError('encoding', 'Invalid Unicode target') from error
    if len(body) > max_script: raise FormatError('limit', 'TextAsset target exceeds bound')
    result = fresh.prefix + struct.pack('<i', len(body)) + body
    result += bytes((-len(result)) % 4)
    check = decode(result, max_script=max_script)
    if check.prefix != fresh.prefix or check.bom != fresh.bom or check.text != text:
        raise FormatError('native_fields', 'Edited native TextAsset did not round-trip')
    return result
