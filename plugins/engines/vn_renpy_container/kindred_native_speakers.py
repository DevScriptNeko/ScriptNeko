# SPDX-License-Identifier: GPL-3.0-only
"""Private source-pinned Kindred Spirits archive and native dialogue overlays."""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import struct

from .kindred_actor_names import DIALECT, DECLARATION, DECLARATION_PIN, MAX_DECLARATION, authored_names
from .archive import PY2_VARIANT, RPA3Python2ArchiveCodec, aliases, length
from .compiled_editable import EditableCompiledRpycLiterals
from .loader_package import capture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError


RPA = {'variant': PY2_VARIANT}
NATIVE = {'variant': DIALECT}
CONFIG = {'variant': 'kindred-7.1.3.1092-native-speakers-v1'}
FORMAT = 'vn_renpy_container:kindred-native-speakers'
ARCHIVE = 'vn_renpy_container:kindred-native-speaker-archive'
MAGIC = b'SNKRCH\x01'
MAX_DOCUMENT = 16 * 1024**2


def split(raw):
    head = len(MAGIC) + 4
    if type(raw) is not bytes or not head < len(raw) <= MAX_DOCUMENT or not raw.startswith(MAGIC):
        raise FormatError('speaker_metadata', 'Expected an exact Kindred Spirits projection')
    size, = struct.unpack_from('<I', raw, len(MAGIC))
    if not 1 <= size <= MAX_DECLARATION or head + size >= len(raw):
        raise FormatError('speaker_metadata', 'Invalid Kindred Spirits character declaration extent')
    return raw[head:head + size], raw[head + size:]


def projected(name):
    return name != DECLARATION and name.endswith(('.rpyc', '.rpymc'))


class KindredNativeSpeakers:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.native = EditableCompiledRpycLiterals(self.cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Expected the exact Kindred Spirits native dialogue projection')

    def _project(self, raw, declarations, native):
        names = authored_names(declarations, self.cancellation)
        plain = self.native.parse(native, NATIVE)
        if any(unit.speaker and unit.speaker not in names for unit in plain.units):
            raise FormatError('speaker_metadata', 'Unexpected native Kindred Spirits speaker identifier')
        units = tuple(replace(unit, speaker=names.get(unit.speaker) or unit.speaker) for unit in plain.units)
        return Document(FORMAT, raw, units, sha256(raw).hexdigest(), plain.diagnostics), plain

    def parse(self, raw, config):
        self.validate_config(config)
        declaration, native = split(raw)
        return self._project(raw, declaration, native)[0]

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != FORMAT:
            raise FormatError('snapshot', 'Expected the original Kindred Spirits document')
        declaration, native = split(document.raw)
        fresh, plain = self._project(document.raw, declaration, native)
        if document != fresh:
            raise FormatError('snapshot', 'Kindred Spirits speaker projection was modified')
        return fresh.raw[:-len(native)] + self.native.render(plain, translations, NATIVE)

    def validate_native_replacement(self, candidate, canonical, config):
        self.validate_config(config)
        supplied, raw = split(candidate)
        declaration, expected = split(canonical)
        if supplied != declaration or sha256(declaration).hexdigest() != DECLARATION_PIN:
            raise FormatError('speaker_metadata', 'Kindred Spirits character declarations are immutable')
        if raw != expected:
            raise FormatError('native_replacement', 'Kindred Spirits native bytes differ from the canonical replacement')


@dataclass(frozen=True, slots=True)
class Snapshot:
    native: ArchiveIndex
    declaration: bytes


class KindredNativeArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ARCHIVE
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.native = RPA3Python2ArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Expected the exact Kindred Spirits scenario archive')

    def inspect(self, source, config):
        self.validate_config(config)
        native = self.native.inspect(source, RPA)
        item = next((m for m in native.members if m.name == DECLARATION), None)
        if not item or not 1 <= item.size <= MAX_DECLARATION:
            raise GameAssetError('speaker_metadata', 'Missing exact Kindred Spirits character declarations')
        raw = BytesIO()
        self.native.read_member(source, native, item.key, raw, RPA)
        declaration = raw.getvalue()
        if sha256(declaration).hexdigest() != DECLARATION_PIN:
            raise GameAssetError('speaker_metadata', 'Kindred Spirits character declarations differ from the verified source')
        head = len(MAGIC) + 4 + len(declaration)
        if any(m.size + head > MAX_DOCUMENT for m in native.members if projected(m.name)):
            raise GameAssetError('limit', 'Kindred Spirits dialogue exceeds its bounds')
        members = tuple(ArchiveMember(m.key, m.name, m.size + (head if projected(m.name) else 0)) for m in native.members)
        return ArchiveIndex(ARCHIVE, members, Snapshot(native, declaration))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot or index != fresh
                or index.state.declaration != fresh.state.declaration
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('snapshot', 'Kindred Spirits archive metadata changed')
        self.native.checked(source, index.state.native, RPA)
        return fresh

    def read_member(self, source, index, member_key, output, config):
        @contextmanager
        def single(_key):
            yield output

        self.read_members(source, index, (member_key,), single, config)

    def read_members(self, source, index, member_keys, open_output, config):
        fresh = self.checked(source, index, config)
        if type(member_keys) is not tuple or len(member_keys) > len(fresh.members) or not callable(open_output):
            raise GameAssetError('contract', 'Expected bounded Kindred Spirits archive read keys')
        declaration = fresh.state.declaration
        prefix = MAGIC + struct.pack('<I', len(declaration)) + declaration

        @contextmanager
        def output(key):
            member = fresh.member(key)
            with open_output(key) as destination:
                if not projected(member.name):
                    yield destination
                    return
                self.native.output(source, destination)
                with BytesIO() as body:
                    yield body
                    self.native.write(destination, prefix)
                    body.seek(0)
                    while block := body.read(65536):
                        self.native.write(destination, block)

        self.native.read_members(source, fresh.state.native, member_keys, output, RPA)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        fresh = self.checked(source, index, config)
        edits = capture(replacements, len(fresh.members))
        self.native.output(source, output)
        native = {}
        for key, stream in edits.items():
            member = fresh.member(key)
            if member.name == DECLARATION or not projected(member.name) or aliases(stream, source) or aliases(stream, output):
                raise GameAssetError('speaker_metadata', 'Only projected Kindred Spirits scripts may change')
            size = length(stream)
            if not 1 <= size <= MAX_DOCUMENT:
                raise GameAssetError('limit', 'Kindred Spirits dialogue replacement exceeds its bounds')
            try:
                declaration, body = split(self.native.read(stream, 0, size))
            except FormatError as error:
                raise GameAssetError('speaker_metadata', 'Invalid Kindred Spirits dialogue projection') from error
            if declaration != fresh.state.declaration:
                raise GameAssetError('speaker_metadata', 'Kindred Spirits character declarations are immutable')
            native[key] = BytesIO(body)
        result = self.native.rebuild(source, fresh.state.native, native, output, RPA)
        self.checked(source, index, config)
        return result
