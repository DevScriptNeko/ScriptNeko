# SPDX-License-Identifier: GPL-3.0-only
"""Bounded startup scene text writer for the admitted Da Capo III R scene."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack, pack_into, unpack_from
from unicodedata import category

from .serialized import SerializedArchiveCodec, VARIANT
from scriptneko.sdk import Document, FormatError, GameAssetError, Unit


ENGINE = {'variant': VARIANT, 'unity_version': '5.5.0f3'}
STOCK = 'c6f746e1bc1861253dd92230b811f14f08b6815e66a7adfcafe5754346cbd344'
STOCK_BYTES = 23944
DISPLAY_OFFSET = 196
TEXT_LIMIT = 1024
STARTUP = {60: 'FontPreloader', 61: 'LoadingBox'}
STOCK_OBJECTS = {60:(1808,17856),61:(1828,18648)}
STOCK_OBJECT_BYTES = 788


def read_field(raw):
    if len(raw) < DISPLAY_OFFSET + 4:
        raise ValueError('Startup TextMeshPro object is truncated')
    size = unpack_from('<I', raw, DISPLAY_OFFSET)[0]
    begin = DISPLAY_OFFSET + 4
    end = begin + size
    tail = end + (-size) % 4
    if size > TEXT_LIMIT or tail > len(raw) or any(raw[end:tail]):
        raise ValueError('Startup TextMeshPro text boundary is invalid')
    return raw[begin:end].decode('utf-8'), tail


def write_field(raw, value):
    current, tail = read_field(raw)
    if not isinstance(value, str) or any(category(char) == 'Cc' for char in value):
        raise ValueError('Startup text must be Unicode without control characters')
    if value == current:
        return raw
    new = value.encode('utf-8')
    if len(new) > TEXT_LIMIT:
        raise ValueError('Startup text exceeds its 1024-byte limit')
    return raw[:DISPLAY_OFFSET] + pack('<I', len(new)) + new + bytes((-len(new)) % 4) + raw[tail:]


def open_objects(raw):
    codec, source = SerializedArchiveCodec(), BytesIO(raw)
    index = codec.inspect(source, ENGINE)
    objects = {}
    for path_id, (metadata_offset, _) in STOCK_OBJECTS.items():
        name = f'class-114/path-p{path_id}.object'
        matches = [member for member in index.members if member.name == name]
        if (len(matches) != 1 or matches[0].state.offset_field != metadata_offset
                or matches[0].state.size_field != metadata_offset + 4):
            raise ValueError('Expected exactly one startup TextMeshPro object')
        native = BytesIO()
        codec.read_member(source, index, matches[0].key, native, ENGINE)
        objects[path_id] = matches[0].key, native.getvalue()
    return codec, source, index, objects


def translate_stock(raw, replacements):
    if sha256(raw).hexdigest() != STOCK:
        raise ValueError('Da Capo startup scene does not match the admitted original')
    if replacements.keys() - STARTUP.keys():
        raise ValueError('Unknown startup text object')
    codec, source, index, objects = open_objects(raw)
    extracted = {path_id:read_field(body)[0] for path_id, (_, body) in objects.items()}
    edits = {objects[path_id][0]:BytesIO(write_field(objects[path_id][1], value))
             for path_id, value in replacements.items()}
    output = BytesIO()
    codec.rebuild(source, index, edits, output, ENGINE)
    return extracted, output.getvalue()


def read_scene(raw):
    if type(raw) is not bytes or not STOCK_BYTES <= len(raw) <= STOCK_BYTES + 2 * (STOCK_OBJECT_BYTES + TEXT_LIMIT + 8):
        raise ValueError('Da Capo startup scene falls outside the exact object size bounds')
    if sha256(raw).hexdigest() == STOCK:
        return raw, translate_stock(raw, {})[0]
    recovered = bytearray(raw[:STOCK_BYTES])
    pack_into('>I', recovered, 4, STOCK_BYTES)
    for metadata_offset, original_offset in STOCK_OBJECTS.values():
        pack_into('<II', recovered, metadata_offset, original_offset, STOCK_OBJECT_BYTES)
    stock = bytes(recovered)
    if len(raw) == STOCK_BYTES or sha256(stock).hexdigest() != STOCK:
        raise ValueError('Da Capo startup scene does not match the admitted original')
    objects = open_objects(raw)[3]
    texts = {path_id:read_field(body)[0] for path_id, (_, body) in objects.items()}
    if translate_stock(stock, texts)[1] != raw:
        raise ValueError('Startup scene contains bytes outside the canonical text edits')
    return stock, texts


class CircusStartupTextCodec:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_unity_container:circus-startup-text-en'
    variant = 'circus-unity55-startup-text-v1'

    @classmethod
    def validate_config(cls, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': cls.variant}:
            raise FormatError('config', 'Select the exact Da Capo III R startup scene layout')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            _, texts = read_scene(raw)
        except (ValueError, GameAssetError) as error:
            raise FormatError('layout', str(error)) from error
        units = tuple(Unit(f'loading-{path_id}', texts[path_id], order=position)
                      for position, path_id in enumerate(STARTUP))
        return Document(self.format_id, raw, units, None)

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected the original Da Capo III R startup document and translation mapping')
        original = self.parse(document.raw, config)
        if document.units != original.units:
            raise FormatError('conflict', 'Da Capo III R startup text identities changed')
        keys = {f'loading-{path_id}':path_id for path_id in STARTUP}
        if translations.keys() - keys.keys():
            raise FormatError('key', 'Unknown Da Capo III R startup field')
        try:
            stock, current = read_scene(document.raw)
            return translate_stock(stock, current | {keys[key]: value for key, value in translations.items()})[1]
        except (ValueError, GameAssetError) as error:
            raise FormatError('render', str(error)) from error
