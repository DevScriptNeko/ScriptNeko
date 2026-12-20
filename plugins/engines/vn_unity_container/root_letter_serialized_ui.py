"""Pinned Unity UI Text for Root Letter's Windows IME placeholder.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveMember, Document, FormatError, GameAssetError, Unit
from .freeze import mapping as capture
from .root_letter_assets import Binding
from .root_letter_ui_assets import textasset_name
from .root_letter_gallery_titles import RootLetterGalleryTitlesAssets, RootLetterGalleryTitlesDispatch
from .snapshot import same

FORMAT = 'vn_unity_container:root-letter-ime-placeholder'
PACKAGE = 'vn_unity_container:root-letter-serialized-ui-assets'
CONFIG = {'variant': 'root-letter-unity53-pc-ime-placeholder-v1'}
NATIVE_PATH_ID = 19161
PREFIX = 252
TEXT_START = PREFIX + 4
MAX_BYTES = 256
PREFIX_SHA = '2e752e3f6538d7dc3451d2c703d0cc760f3f6b37e28282b909ab5c4d85d41764'


def qualifies(raw):
    return type(raw) is bytes and TEXT_START <= len(raw) <= TEXT_START + MAX_BYTES and sha256(raw[:PREFIX]).hexdigest() == PREFIX_SHA


def valid(value):
    return type(value) is str and bool(value.strip()) and value.isprintable() and not any(c in value for c in '<>{}\\')


@dataclass(frozen=True, slots=True)
class Placeholder:
    prefix: bytes
    text: str


class RootLetterImePlaceholder:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Root Letter Windows IME placeholder')

    def parse(self, raw, config):
        self.validate_config(config)
        if not qualifies(raw):
            raise FormatError('variant', 'Native Root Letter Unity UI component has an unexpected identity')
        size, = unpack_from('<I', raw, PREFIX)
        end = TEXT_START + size
        if (not 1 <= size <= MAX_BYTES or len(raw) != (end + 3) & ~3 or any(raw[end:])):
            raise FormatError('bounds', 'Unexpected Unity UI Text wire alignment')
        try:
            text = raw[TEXT_START:end].decode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid UTF-8 in native placeholder') from error
        if not valid(text):
            raise FormatError('variant', 'Unsupported native placeholder content')
        return Document(FORMAT, raw, (Unit('m_Text', text, order=0),), Placeholder(raw[:PREFIX], text))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            raise FormatError('contract', 'Expected a native Unity IME text document')
        try:
            targets = capture(translations, 1)
        except ValueError as error:
            raise FormatError('mapping', 'Cannot capture a Unity IME replacement') from error
        original = self.parse(document.raw, config)
        if not same(original, document) or targets.keys() - {'m_Text'}:
            raise FormatError('snapshot', 'Unity IME component identity changed')
        target = targets.get('m_Text', original.state.text)
        if target == original.state.text:
            return original.raw
        if not valid(target):
            raise FormatError('variant', 'A native placeholder requires printable literal characters')
        encoded = target.encode('utf8')
        if len(encoded) > MAX_BYTES:
            raise FormatError('bounds', 'Native placeholder text exceeds its byte budget')
        return original.state.prefix + pack('<I', len(encoded)) + encoded + bytes(-len(encoded) % 4)


class RootLetterSerializedUIDispatch(RootLetterGalleryTitlesDispatch):
    def handler(self, raw):
        if qualifies(raw):
            return RootLetterImePlaceholder(), CONFIG
        return super().handler(raw)


class RootLetterSerializedUIAssets(RootLetterGalleryTitlesAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterSerializedUIDispatch

    @staticmethod
    def _confirmed_story(config):
        return isinstance(config, Mapping) and 'dialogue_scope' in config

    def validate_config(self, config):
        if self._confirmed_story(config):
            if config['dialogue_scope'] != 'confirmed-story-dialogue-v1' or config.get('resource') != 'resources':
                raise GameAssetError('config', 'Select the exact Root Letter English dialogue subset')
            config = {key: value for key, value in config.items() if key != 'dialogue_scope'}
        super().validate_config(config)

    def _without_shougen(self, sources, config, index, native, bindings):
        # ResourceManager points to TextAsset 3045, whose CLR fields are name, imageName and explain.
        stock = tuple(member for member in native.members if member.state.path_id == 3045)
        if len(stock) != 1 or stock[0].state.class_id != 49 or stock[0].size != 1448:
            raise GameAssetError('variant', 'The exact Root Letter evidence table is missing')
        member = stock[0]
        key = f'dialogue-{member.state.ordinal:06d}'
        binding = bindings.get(key)
        if binding is None or binding.native_key != member.key:
            raise GameAssetError('variant', 'The Root Letter evidence table has an unexpected identity')
        source, _ = self.native_paths(config)
        raw = self.archive.read(sources[source], binding.start, binding.size)
        if textasset_name(raw) != b'dbShougen' or sha256(raw).hexdigest() != '0f652e860b3488ff4b2039ccfd873b9fb4a02e9b3700fa6cc6126272544de886':
            raise GameAssetError('variant', 'The Root Letter evidence table is outside the confirmed edition')
        bindings.pop(key)
        return replace(index, members=tuple(row for row in index.members if row.key != key))

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        if config.get('resource', 'resources') != 'resources':
            return index, native, bindings
        source, _ = self.native_paths(config)
        targets = tuple(m for m in native.members if m.state.path_id == NATIVE_PATH_ID and m.state.class_id == 114)
        if len(targets) != 1:
            raise GameAssetError('variant', 'The pinned edition must contain its native IME placeholder')
        target, = targets
        start = native.state.data_offset + target.state.relative_offset
        if target.size > TEXT_START + MAX_BYTES:
            raise GameAssetError('bounds', 'Native IME component exceeds its byte budget')
        try:
            RootLetterImePlaceholder().parse(self.archive.read(sources[source], start, target.size), CONFIG)
        except FormatError as error:
            raise GameAssetError('variant', 'Native IME component has an unqualified layout') from error
        key = f'ime-placeholder-{target.state.ordinal:06d}'
        member = ArchiveMember(key, 'display/windows-ime--19161.uiplaceholder', target.size)
        bindings[key] = Binding(target.key, start, target.size, None)
        index = replace(index, members=(*index.members, member))
        if self._confirmed_story(config):
            index = self._without_shougen(sources, config, index, native, bindings)
        return index, native, bindings
