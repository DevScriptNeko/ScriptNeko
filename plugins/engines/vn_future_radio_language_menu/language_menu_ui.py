# SPDX-License-Identifier: GPL-3.0-only
"""The four explicit language menu literals in Future Radio's Windows Unity scene."""

from hashlib import sha256
from io import BytesIO
from struct import pack, unpack_from

from plugins.vn_unity_container.archive import _aliases, _size
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from plugins.vn_unity_container.snapshot import same
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit


PROVIDER = 'vn_future_radio_language_menu'
ARCHIVE_ID = PROVIDER + ':serialized-language-menu'
FORMAT_ID = PROVIDER + ':tmp-language-label'
VERSION = '1.0.0'
CONFIG = {'variant': 'future-radio-exact-2021-language-menu'}
UNITY = {'variant': SERIALIZED, 'unity_version': '2021.2.11f1'}
TEXT_AT = 88
SUFFIX = 408
MAX_BYTES = 64
OPTIONS = {
    3712: ('simplified-chinese', 2, 3909, '4bdbe4f3b72d87de209c085400cf61769669e632f6dddd90e51ccb6eeac705db', '0c8f632027458c3dbcbe27ba403c935e8aaf78ade21dd639f196b66ae98c5e81'),
    3718: ('traditional-chinese', 3, 3868, '75e4b1444006b9008f1887a27852862af89f6cfd69b8c912f72129d1ce4c5e2e', '629f978c2a5656fbda0f3f458f505844a481357edd0981ef63035d8967655c8a'),
    3721: ('japanese', 0, 3794, '394ad7bc7020dbf4b58af1b0cf6aad5b689624d9d01670c1070099c0cd2948d7', 'ce1e9049ac213c716e73069bced728a3a3caa26a33573f7a87a922f1fba7ba95'),
    3730: ('english', 1, 3927, '1f2af1a73a5d63c440011caf6d2b6e2f927235ba7ab7996d04441ecc61ef185a', '94f194af9ee8c114d7e52435f3fc85eefa1130545750f4c8b99d6bf2ed2d0fa7'),
}
BY_NAME = {row[0]: (path, *row) for path, row in OPTIONS.items()}


def text_ok(value):
    return (type(value) is str and bool(value.strip()) and value.isprintable()
            and not any(char in value for char in '<>{}\\') and len(value.encode('utf-8')) <= MAX_BYTES)


def decode_label(raw):
    if type(raw) is not bytes or not TEXT_AT + 4 + SUFFIX < len(raw) <= TEXT_AT + 4 + MAX_BYTES + SUFFIX:
        raise FormatError('bounds', 'Unexpected Future Radio language label extent')
    size, = unpack_from('<I', raw, TEXT_AT)
    start = TEXT_AT + 4
    stop = start + size
    aligned = (stop + 3) & ~3
    if not 1 <= size <= MAX_BYTES or len(raw) - aligned != SUFFIX or any(raw[stop:aligned]):
        raise FormatError('bounds', 'Invalid aligned Future Radio language caption')
    digest = sha256(raw[:TEXT_AT] + raw[aligned:]).hexdigest()
    matches = [item for item in OPTIONS.values() if item[3] == digest]
    if len(matches) != 1:
        raise FormatError('variant', 'Future Radio caption owner or text component metadata changed')
    try:
        text = raw[start:stop].decode('utf-8', 'strict')
    except UnicodeDecodeError as error:
        raise FormatError('encoding', 'The language caption must be UTF-8') from error
    if not text_ok(text):
        raise FormatError('literal', 'Use one printable language name')
    return matches[0][0], aligned, text


class FutureRadioLanguageLabel:
    api_version = 1
    format_id = FORMAT_ID
    version = VERSION

    @staticmethod
    def validate_config(config):
        if dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Future Radio language label variant')

    def parse(self, raw, config):
        self.validate_config(config)
        identity, end, text = decode_label(raw)
        return Document(FORMAT_ID, raw, (Unit(identity, text, order=0),), (identity, end))

    def render(self, document, translations, config):
        parsed = self.parse(document.raw, config)
        identity, end = parsed.state
        if not same(parsed, document) or set(translations) - {identity}:
            raise FormatError('snapshot', 'Future Radio language item identity changed')
        old = parsed.units[0].source
        text = translations.get(identity, old)
        if text == old:
            return parsed.raw
        if not text_ok(text):
            raise FormatError('literal', 'Use a printable language label of no more than 64 UTF-8 bytes')
        value = text.encode('utf-8')
        return parsed.raw[:TEXT_AT] + pack('<I', len(value)) + value + bytes(-len(value) % 4) + parsed.raw[end:]


class FutureRadioLanguageMenuArchive:
    api_version = 1
    codec_id = ARCHIVE_ID
    version = VERSION
    can_write = True

    def __init__(self):
        self.base = SerializedArchiveCodec()

    @staticmethod
    def validate_config(config):
        if dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the exact Future Radio scene option')

    def inspect(self, source, config):
        self.validate_config(config)
        native = self.base.inspect(source, UNITY)
        ids = {item.state.path_id: item for item in native.members}
        members = []
        for key, instruction in OPTIONS.items():
            identity, language, handler, _, expected = instruction
            if key not in ids or handler not in ids or any(ids[number].state.class_id != 114 for number in (key, handler)):
                raise GameAssetError('variant', 'Future Radio language label or handler is missing')
            control = self.read(source, native, ids[handler])
            if sha256(control).hexdigest() != expected or unpack_from('<I', control, 32)[0] != language:
                raise GameAssetError('variant', 'Future Radio language-selection mapping changed')
            raw = self.read(source, native, ids[key])
            if decode_label(raw)[0] != identity:
                raise GameAssetError('variant', 'Future Radio language label ID does not own this caption')
            members.append(ArchiveMember(identity, identity + '.frlabel', ids[key].size, ids[key]))
        return ArchiveIndex(self.codec_id, tuple(members), native)

    def read(self, source, native, member):
        start = native.state.data_offset + member.state.relative_offset
        return self.base.read(source, start, member.size)

    def read_member(self, source, prior, key, output, config):
        self.validate_config(config)
        fresh = self.inspect(source, config)
        if prior != fresh or prior.state != fresh.state:
            raise GameAssetError('snapshot', 'Future Radio language scene changed after import')
        self.base.read_member(source, prior.state, prior.member(key).state.key, output, UNITY)

    def rebuild(self, source, prior, replacements, output, config):
        self.validate_config(config)
        fresh = self.inspect(source, config)
        if prior != fresh or prior.state != fresh.state or _aliases(source, output):
            raise GameAssetError('snapshot', 'Future Radio language scene changed during export')
        verified = {}
        scope = FutureRadioLanguageLabel()
        for identity, stream in replacements.items():
            member = prior.member(identity)
            if _aliases(stream, source) or _aliases(stream, output) or not 0 < _size(stream) <= TEXT_AT + 4 + MAX_BYTES + SUFFIX:
                raise GameAssetError('stream', 'Invalid Future Radio language replacement stream')
            stream.seek(0)
            raw = stream.read(TEXT_AT + 5 + MAX_BYTES + SUFFIX)
            original = scope.parse(self.read(source, prior.state, member.state), CONFIG)
            updated = scope.parse(raw, CONFIG)
            if updated.units[0].key != identity or scope.render(original, {identity: updated.units[0].source}, CONFIG) != raw:
                raise GameAssetError('variant', 'Changes must preserve the exact language binding and nontext fields')
            verified[member.state.key] = BytesIO(raw)
        self.base.rebuild(source, prior.state, verified, output, UNITY)
