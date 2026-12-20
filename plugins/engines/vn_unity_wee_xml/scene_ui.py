# SPDX-License-Identifier: GPL-3.0-only
"""Edit exact terminal UnityEngine.UI.Text strings in the WEE HD options scene."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
import struct

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_unity_wee_xml:scene-option-label'
CONFIG = {'variant': 'wee-hd-unity2018-class114-options-v1'}
PREFIX = 124
MAX_BYTES = 1024
CONTROLS = re.compile(r'\{[^{}\r\n]{1,64}\}|<[^<>\r\n]{1,100}>|\\[nrt]')


@dataclass(frozen=True)
class Label:
    prefix: bytes
    value: str


def parse(raw):
    if type(raw) is not bytes or not 128 < len(raw) <= 128 + MAX_BYTES:
        raise FormatError('variant', 'Expected a bounded WEE HD options label')
    game_object_file, game_object_id, enabled, script_file, script_id, owner_name_size = struct.unpack_from('<iqIiqI', raw)
    if not (game_object_file == 0 and game_object_id > 0 and enabled == 1 and script_file == 1
            and script_id == 467 and owner_name_size == 0):
        raise FormatError('variant', 'Expected the exact native WEE HD UnityEngine.UI.Text component')
    size = struct.unpack_from('<I', raw, PREFIX)[0]
    end = PREFIX + 4 + size
    if not 1 <= size <= MAX_BYTES or len(raw) != end + (-size % 4) or any(raw[end:]):
        raise FormatError('variant', 'Unrecognized String terminal format or alignment')
    try:
        text = raw[PREFIX + 4:end].decode('utf8')
    except UnicodeError as error:
        raise FormatError('encoding', 'Native option labels require UTF-8') from error
    if not text.strip() or any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise FormatError('variant', 'Native option labels must be printable')
    return Label(raw[:PREFIX], text)


class WeeOptionsLabel:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact WEE HD options label variant')

    def parse(self, raw, config):
        self.validate_config(config)
        label = parse(raw)
        return Document(FORMAT, raw, (Unit('m_Text', label.value),), label)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != FORMAT or document != self.parse(document.raw, config):
            raise FormatError('snapshot', 'Expected the original WEE HD options projection')
        if not isinstance(translations, Mapping) or len(translations) > 1 or set(translations) - {'m_Text'}:
            raise FormatError('key', 'Expected only m_Text if changing this label')
        value = translations.get('m_Text', document.state.value)
        if value == document.state.value:
            return document.raw
        if (type(value) is not str or not 1 <= len(value) <= MAX_BYTES or not value.strip()
                or any(ord(char) < 32 or ord(char) == 127 for char in value)
                or CONTROLS.findall(value) != CONTROLS.findall(document.state.value)
                or any(char in value for char in '<>{}\\')):
            raise FormatError('controls', 'Expected a printable WEE HD label with no formatting controls')
        try:
            raw = value.encode('utf8')
        except UnicodeError as error:
            raise FormatError('encoding', 'Option labels require UTF-8') from error
        if len(raw) > MAX_BYTES:
            raise FormatError('limit', 'Encoded option label exceeds its extent')
        native = document.state.prefix + struct.pack('<I', len(raw)) + raw + bytes(-len(raw) % 4)
        if parse(native) != Label(document.state.prefix, value):
            raise FormatError('verification', 'Rebuilt native label could not be verified')
        return native
