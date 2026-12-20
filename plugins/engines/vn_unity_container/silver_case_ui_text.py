# SPDX-License-Identifier: GPL-3.0-only
"""One exact Unity 5.4 class114 UnityEngine.UI.Text terminal m_Text literal."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
import struct

from .grasshopper_message import CONTROLS
from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_unity_container:silver-case-ui-text'
CONFIG = {'variant': 'silver-case-unity54-class114-ui-text-v1'}
MSCRIPT_PATH_ID = 1709
PREFIX_BYTES = 252
MAX_LITERAL_BYTES = 4096
NAME = b'UnityEngine.UI.MaskableGraphic+CullStateChangedEvent, UnityEngine.UI, Version=1.0.0.0, Culture=neutral, PublicKeyToken=null'
FORMAT_TOKENS = re.compile(r'\{[0-9]{1,8}(?:,[+-]?[0-9]{1,8})?(?::[^{}\r\n]{1,64})?\}')


@dataclass(frozen=True)
class UiText:
    prefix: bytes
    text: str
    tokens: tuple[str, ...]


def valid_text(value):
    if type(value) is not str or not value.strip() or len(value)>MAX_LITERAL_BYTES:
        return False
    if any(ord(c) < 32 and c not in '\r\n\t' or ord(c) == 127 for c in value):
        return False
    try:
        return len(value.encode('utf8','strict')) <= MAX_LITERAL_BYTES
    except UnicodeError:
        return False


def literal_tokens(text):
    return tuple(CONTROLS.findall(text)) + tuple(FORMAT_TOKENS.findall(text))


def parse_native(raw):
    if type(raw) is not bytes or not 256 <= len(raw) <= 256+MAX_LITERAL_BYTES:
        raise FormatError('variant','UI Text requires bounded native Unity component bytes')
    file_id, asset_id = struct.unpack_from('<iq',raw,16)
    if (not 1 <= file_id <= 256 or asset_id != MSCRIPT_PATH_ID or raw[12:16] != b'\1\0\0\0'
            or raw[28:32] != bytes(4) or struct.unpack_from('<I',raw,68)[0] != len(NAME)
            or raw[72:72+len(NAME)] != NAME or any(raw[72+len(NAME):196])):
        raise FormatError('variant','UI Text requires its exact Unity 5.4 component marker')
    sz=struct.unpack_from('<I',raw,PREFIX_BYTES)[0]
    if not 1<=sz<=MAX_LITERAL_BYTES or len(raw)!=256+((sz+3)//4)*4 or any(raw[256+sz:]):
        raise FormatError('variant','UI text native terminal string is outside its exact layout')
    try:
        value=raw[256:256+sz].decode('utf8','strict')
    except UnicodeError as error:
        raise FormatError('encoding','Native UI text is invalid UTF-8') from error
    if not valid_text(value):
        raise FormatError('variant','Blank or malformed native UI text stays opaque')
    return UiText(raw[:PREFIX_BYTES],value,literal_tokens(value))


class SilverCaseUiText:
    api_version=1
    version='1.0.0'
    format_id=ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config','Select the exact The Silver Case Unity UI text variant')

    def parse(self, raw, config):
        self.validate_config(config)
        original=parse_native(raw)
        return Document(ID,raw,(Unit('m_Text',original.text,order=0),),original)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != ID or not isinstance(translations,Mapping):
            raise FormatError('contract','Expected a native Unity UI document and replacement mapping')
        original=self.parse(document.raw,config)
        if original.units != document.units:
            raise FormatError('identity','Native Unity UI component identity changed')
        if not set(translations)<= {'m_Text'}:
            raise FormatError('key','Unknown native Unity UI field')
        value=translations.get('m_Text',original.state.text)
        if value==original.state.text:
            return document.raw
        if not valid_text(value) or literal_tokens(value) != original.state.tokens:
            raise FormatError('controls','Keep Unity UI text control sequences and native length bounds')
        encoded=value.encode('utf8')
        native=original.state.prefix+struct.pack('<I',len(encoded))+encoded+bytes(-len(encoded)%4)
        assert parse_native(native).text==value
        return native
