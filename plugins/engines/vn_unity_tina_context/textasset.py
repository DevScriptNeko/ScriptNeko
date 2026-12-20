# SPDX-License-Identifier: GPL-3.0-only
"""Bounded two-field TextAsset body for pinned Unity 2017.4.25f1 SerializedFile v17.

Independent wire facts: length-prefixed UTF-8 name and byte script, zero-aligned
at four-byte boundaries. This module is an inert field projection; it does not
read a SerializedFile, choose objects, interpret XML or execute game code.
The caller must pin the enclosing SerializedFile version, object class and
Unity version and freshly validate its native document snapshot.
"""
from dataclasses import dataclass
import struct

from scriptneko.sdk import FormatError

MAX_NAME, MAX_SCRIPT, MAX_OBJECT = 4096, 1024 * 1024, 2 * 1024 * 1024


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class NativeScript:
    prefix: bytes
    bom: bytes
    text: str
    suffix: bytes
    raw: bytes


def decode(raw):
    if type(raw) is not bytes or not 8 <= len(raw) <= MAX_OBJECT:
        fail('limit', 'TextAsset requires bounded immutable native bytes')
    pos = 0
    def field(maximum):
        nonlocal pos
        if len(raw)-pos < 4:fail('native_fields', 'Truncated TextAsset field length')
        count=struct.unpack_from('<i',raw,pos)[0];pos+=4
        if count < 0 or count > maximum:fail('limit', 'TextAsset field length exceeds its bound')
        if count > len(raw)-pos:fail('native_fields', 'TextAsset field exceeds its object')
        value=raw[pos:pos+count];pos+=count
        padding=(-pos)%4
        if padding > len(raw)-pos:fail('native_padding', 'Truncated TextAsset alignment')
        if any(raw[pos:pos+padding]):fail('native_padding', 'Nonzero TextAsset alignment is unsupported')
        pos+=padding
        return value
    name=field(MAX_NAME)
    try:name_text=name.decode('utf-8','strict')
    except UnicodeError as error:raise FormatError('encoding','TextAsset name must be strict UTF-8') from error
    if any(ord(c)<32 or ord(c)==127 for c in name_text):fail('native_fields','TextAsset name has control characters')
    script_start=pos
    script=field(MAX_SCRIPT)
    if pos!=len(raw):fail('native_fields','Unknown TextAsset trailing data is unsupported')
    bom=b'\xef\xbb\xbf' if script.startswith(b'\xef\xbb\xbf') else b''
    try:text=script[len(bom):].decode('utf-8','strict')
    except UnicodeError as error:raise FormatError('encoding','TextAsset script must be strict UTF-8') from error
    return NativeScript(raw[:script_start],bom,text,b'',raw)


def encode(state, text):
    if type(state) is not NativeScript or type(text) is not str:
        fail('native_fields','TextAsset render requires its native snapshot and Unicode text')
    # Do not invoke equality, concatenation or other methods on a caller-owned
    # subclass. Treat every snapshot field as untrusted, and use only the
    # freshly parsed built-in values for constructing native output.
    if (type(state.prefix) is not bytes or type(state.bom) is not bytes or
        type(state.text) is not str or type(state.suffix) is not bytes or
        type(state.raw) is not bytes):
        fail('snapshot','TextAsset native snapshot has invalid field types')
    native = decode(state.raw)
    if (state.prefix != native.prefix or state.bom != native.bom or
        state.text != native.text or state.suffix != native.suffix):
        fail('snapshot','TextAsset native snapshot has changed')
    if len(text)>MAX_SCRIPT:fail('limit','Edited TextAsset text exceeds the character bound')
    try:script=native.bom+text.encode('utf-8','strict')
    except UnicodeError as error:raise FormatError('encoding','TextAsset target must be strict UTF-8') from error
    if len(script)>MAX_SCRIPT:fail('limit','Edited TextAsset script exceeds one MiB')
    if text==native.text:return native.raw
    output=native.prefix+struct.pack('<i',len(script))+script
    output+=bytes((-len(output))%4)
    if len(output)>MAX_OBJECT:fail('limit','Edited TextAsset exceeds native object bound')
    fresh=decode(output)
    if (fresh.prefix!=native.prefix or fresh.bom!=native.bom or fresh.text!=text or fresh.suffix!=native.suffix):
        fail('native_fields','Edited TextAsset failed its native-field roundtrip')
    return output
