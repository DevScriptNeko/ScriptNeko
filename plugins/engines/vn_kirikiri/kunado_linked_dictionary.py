"""Literal Kunado speaker association; only local scenario bytes supply names.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace
import json
import re
import struct

from scriptneko.sdk import Document, FormatError

from .kunado_dictionary import MAX_BYTES, MAX_ROWS, Scanner, StaticDictionary, VARIANT as NATIVE_VARIANT

from .kunado_punctuation import PunctuationDictionary, VARIANT as PUNCTUATION_NATIVE_VARIANT

FORMAT = 'vn_kirikiri:kunado-linked-dictionary'
VARIANT = 'kunado-linked-dictionary-v1'
META_MAX = 4 * 1024 * 1024
MAGIC = b'SNK-KUNADO-SPEAKERS\x00'
IDENTIFIER = re.compile(r'[A-Za-z0-9_-]{1,100}')
TAGS = re.compile(
    r'@api_message_code_out[ \t]+sc="([A-Za-z0-9_-]{1,32})"'
    r'[ \t]+mes_no="([A-Za-z0-9_-]{1,100})"'
    r'[ \t]+char_no=[0-9-]+[ \t]+emo_no=[0-9-]+[ \t]+face=[0-9-]+'
    r'[ \t]+name_no="([A-Za-z0-9_-]{1,100})"[ \t]+se="[^"\r\n\\]{0,120}"'
)


def assignments(raw):
    if type(raw) is not bytes or len(raw) > MAX_BYTES:
        raise FormatError('limit', 'Scenario exceeds speaker scan bounds')
    try:
        text = raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Scenario encoding differs from pinned edition') from error
    for line in text.splitlines():
        match = TAGS.fullmatch(line.strip(' \t'))
        if match:
            yield match.groups()


def identities(native):
    text = native.decode('utf-8-sig')
    scanner = Scanner(text)
    scanner.token('tf.nowMessageLang')
    scanner.token('=')
    scenario, _, _, _, _ = scanner.quoted()
    scanner.token(';')
    scanner.token('tf.langScenario')
    scanner.token('=')
    scanner.token('%[')
    keys = []
    while True:
        scanner.skip()
        if text[scanner.pos:scanner.pos + 1] == ']':
            break
        key, _, _, _, _ = scanner.quoted()
        scanner.token('=>')
        scanner.quoted()
        keys.append(key)
        if len(keys) > MAX_ROWS:
            raise FormatError('limit', 'Dictionary contains too many keys')
        scanner.skip()
        if text[scanner.pos:scanner.pos + 1] != ',':
            break
        scanner.pos += 1
    return scenario, keys


def envelope(native, metadata):
    if len(metadata) > META_MAX:
        raise FormatError('limit', 'Speaker metadata exceeds its byte budget')
    return native + metadata + struct.pack('<I', len(metadata)) + MAGIC


def split(raw):
    if (type(raw) is not bytes or len(raw) > MAX_BYTES + META_MAX + 32
            or not raw.endswith(MAGIC) or len(raw) < len(MAGIC) + 5):
        raise FormatError('envelope', 'Expected a locally projected dictionary with speaker metadata')
    end = len(raw) - len(MAGIC) - 4
    length, = struct.unpack_from('<I', raw, end)
    start = end - length
    if not 0 < length <= META_MAX or not 0 < start <= MAX_BYTES:
        raise FormatError('envelope', 'Speaker metadata exceeds its layout bounds')
    return raw[:start], raw[start:end]


def encode_links(links):
    return json.dumps(links, separators=(',', ':'), ensure_ascii=True).encode('ascii')


class LinkedKunadoDictionary:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    variant = VARIANT
    dictionary_type = StaticDictionary
    native_variant = NATIVE_VARIANT

    def __init__(self):
        self.native = self.dictionary_type()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': self.variant}:
            raise FormatError('config', 'Select the explicit locally linked dictionary variant')

    def parse(self, raw, config):
        self.validate_config(config)
        native, metadata = split(raw)
        original = self.native.parse(native, {'variant': self.native_variant})
        _, keys = identities(native)
        try:
            links = json.loads(metadata)
            if (type(links) is not dict or len(links) > len(keys)
                    or any(type(key) is not str or type(name) is not str or not IDENTIFIER.fullmatch(name)
                           for key, name in links.items())
                    or not links.keys() <= set(keys) or encode_links(links) != metadata):
                raise ValueError()
        except (ValueError, RecursionError) as error:
            raise FormatError('envelope', 'Invalid canonical dictionary speaker metadata') from error
        units = tuple(replace(unit, speaker=links.get(keys[int(unit.key[5:])])) for unit in original.units)
        return Document(self.format_id, raw, units, original)

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected a linked dictionary snapshot')
        raw = document.raw
        fresh = self.parse(raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Linked dictionary differs from its fresh projection')
        _, metadata = split(raw)
        changed = self.native.render(fresh.state, translations, {'variant': self.native_variant})
        if document != fresh:
            raise FormatError('snapshot', 'Linked dictionary changed during render')
        return envelope(changed, metadata)


class LinkedKunadoPunctuationDictionary(LinkedKunadoDictionary):
    format_id = 'vn_kirikiri:kunado-linked-punctuation-dictionary'
    variant = 'kunado-linked-punctuation-dictionary-v1'
    dictionary_type = PunctuationDictionary
    native_variant = PUNCTUATION_NATIVE_VARIANT