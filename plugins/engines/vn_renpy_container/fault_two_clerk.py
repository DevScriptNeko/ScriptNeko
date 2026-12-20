# SPDX-License-Identifier: GPL-3.0-only
"""Project two proven English speaker links from the locally installed actor table."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError

from .archive import PY2_VARIANT, RPA3Python2ArchiveCodec, aliases, length
from .compiled import CANDIDATE_RPC2_VARIANT, _frame
from .compiled_graph import parse_graph
from .compiled_ui import CompiledDisplayText, attrs, scalar, symbol
from .fault_two_actor_envelope import prefix as base_prefix, split as base_split
from .loader_package import capture


ARCHIVE = 'vn_renpy_container:fault-two-en-localized-speaker-archive'
FORMAT = 'vn_renpy_container:fault-two-en-localized-clerk'
UI_FORMAT = 'vn_renpy_container:fault-two-exact-base-ui'
CONFIG = {'variant': 'fault-two-en-localized-clerk-v1'}
RPA = {'variant': PY2_VARIANT}
PARENT = {'variant': CANDIDATE_RPC2_VARIANT, 'projection': 'all'}
METADATA = 'tl/english/actors.rpyc'
CHAPTER = 'tl/english/chap2_firstworldorder.rpyc'
IDENTITIES = {'rpyc-slot-02-literal-080701', 'rpyc-slot-02-literal-080781'}
ACTIVE_KEY_SHA256 = '2c5f0b3a81b693a131ab5588646e116298206067e07e05ae7b2b538c266543c2'
MAGIC = b'SNFT2EN\x01'
MAX_METADATA = 64 * 1024
MAX_DOCUMENT = 4 * 1024 * 1024


def config_exact(config):
    return isinstance(config, Mapping) and dict(config) == CONFIG


def display_label(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_METADATA:
        raise FormatError('speaker_metadata', 'Expected the bounded English actor table')
    graph = parse_graph(_frame(raw, CANDIDATE_RPC2_VARIANT).payload, symbolic_items=True)
    names = []
    for node in range(len(graph.nodes)):
        if symbol(graph, node) != ('renpy.ast', 'TranslateString'):
            continue
        fields = attrs(graph, node)
        old = graph.nodes[scalar(graph, fields['old'][0])].value
        if type(old) is str and sha256(old.encode()).hexdigest() == ACTIVE_KEY_SHA256:
            names.append(graph.nodes[scalar(graph, fields['new'][0])].value)
    if (len(names) != 1 or type(names[0]) is not str or not 1 <= len(names[0]) <= 80
            or not names[0].isprintable() or not names[0].strip()):
        raise FormatError('speaker_metadata', 'The selected localized actor field is missing or invalid')
    return names[0]


def header(actors):
    return MAGIC + pack('<I', len(actors)) + actors


def split(raw):
    offset = len(MAGIC) + 4
    if type(raw) is not bytes or not offset < len(raw) <= MAX_DOCUMENT or not raw.startswith(MAGIC):
        raise FormatError('speaker_metadata', 'Expected the localized actor envelope')
    size, = unpack_from('<I', raw, len(MAGIC))
    end = size + offset
    if not 0 < size <= MAX_METADATA or end >= len(raw):
        raise FormatError('speaker_metadata', 'Invalid actor table extent')
    return raw[offset:end], raw[end:]


class FaultTwoClerkText:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT
    can_write = True

    def __init__(self):
        self.native = CompiledDisplayText()

    @staticmethod
    def validate_config(config):
        if not config_exact(config):
            raise FormatError('config', 'Select the exact Fault Two English actor projection')

    def project(self, raw):
        actors, scene = split(raw)
        label = display_label(actors)
        plain = self.native.parse(scene, PARENT)
        if {unit.key for unit in plain.units if unit.speaker == 'clerk'} != IDENTITIES:
            raise FormatError('speaker_metadata', 'The two original clerk operands differ from the witnessed scene')
        units = tuple(replace(unit, speaker=label) if unit.key in IDENTITIES else unit for unit in plain.units)
        return Document(FORMAT, raw, units, sha256(raw).hexdigest(), plain.diagnostics), actors, plain

    def parse(self, raw, config):
        self.validate_config(config)
        return self.project(raw)[0]

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != FORMAT:
            raise FormatError('snapshot', 'Expected the original Fault Two English actor projection')
        current, actors, scene = self.project(document.raw)
        if document != current:
            raise FormatError('snapshot', 'The original localized actor projection changed')
        return header(actors) + self.native.render(scene, translations, PARENT)


class FaultTwoScopedUi:
    """Keep the inherited base-actor package envelope for screen-only documents."""

    api_version = 1
    version = '1.0.0'
    format_id = UI_FORMAT
    can_write = True

    def __init__(self):
        self.native = CompiledDisplayText()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or config.get('variant') != CANDIDATE_RPC2_VARIANT or config.get('projection') != 'ui-only':
            raise FormatError('config', 'Select the exact Fault Two base-screen projection')
        self.native.validate_config(config)

    def project(self, raw, config):
        self.validate_config(config)
        actors, scene = base_split(raw)
        plain = self.native.parse(scene, config)
        return Document(UI_FORMAT, raw, plain.units, sha256(raw).hexdigest(), plain.diagnostics), actors, plain

    def parse(self, raw, config):
        return self.project(raw, config)[0]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != UI_FORMAT:
            raise FormatError('snapshot', 'Expected the original Fault Two base-screen document')
        current, actors, plain = self.project(document.raw, config)
        if current != document:
            raise FormatError('snapshot', 'The original Fault Two base-screen document changed')
        return base_prefix(actors) + self.native.render(plain, translations, config)


@dataclass(frozen=True, slots=True)
class Snapshot:
    native: ArchiveIndex
    actors: bytes


class FaultTwoClerkArchive:
    api_version = 1
    batch_read_api_version = 1
    version = '1.0.0'
    codec_id = ARCHIVE
    can_write = True

    def __init__(self):
        self.native = RPA3Python2ArchiveCodec()

    @staticmethod
    def validate_config(config):
        if not config_exact(config):
            raise GameAssetError('config', 'Expected the exact Fault Two English actor archive')

    def inspect(self, source, config):
        self.validate_config(config)
        native = self.native.inspect(source, RPA)
        documents = {member.name: member for member in native.members if member.name in (METADATA, CHAPTER)}
        if documents.keys() != {METADATA, CHAPTER} or not 0 < documents[METADATA].size <= MAX_METADATA:
            raise GameAssetError('speaker_metadata', 'The original English actor table and chapter are required')
        with BytesIO() as raw:
            self.native.read_member(source, native, documents[METADATA].key, raw, RPA)
            actors = raw.getvalue()
        try:
            display_label(actors)
        except FormatError as error:
            raise GameAssetError('speaker_metadata', 'Cannot resolve the authored English actor label') from error
        growth = len(header(actors))
        if documents[CHAPTER].size + growth > MAX_DOCUMENT:
            raise GameAssetError('limit', 'The projected Fault Two English chapter exceeds its bound')
        members = tuple(ArchiveMember(m.key, m.name, m.size+growth) if m.name==CHAPTER else m for m in native.members)
        return ArchiveIndex(ARCHIVE, members, Snapshot(native, actors))

    def checked(self, source, index, config):
        current = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot or index!=current
                or index.state!=current.state
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            raise GameAssetError('snapshot', 'The original Fault Two English archive changed')
        return current.state

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def single(_key):
            yield output

        self.read_members(source, index, (key,), single, config)

    def read_members(self, source, index, keys, factory, config):
        state = self.checked(source, index, config)

        @contextmanager
        def outputs(key):
            with factory(key) as target:
                if index.member(key).name != CHAPTER:
                    yield target
                    return
                self.native.output(source, target)
                with BytesIO() as raw:
                    yield raw
                    self.native.write(target, header(state.actors))
                    self.native.write(target, raw.getvalue())

        self.native.read_members(source, state.native, keys, outputs, RPA)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        state = self.checked(source, index, config)
        edits = capture(replacements, len(index.members))
        self.native.output(source, output)
        for key, stream in edits.items():
            if index.member(key).name != CHAPTER:
                continue
            if aliases(stream, source) or aliases(stream, output) or not 0 < length(stream) <= MAX_DOCUMENT:
                raise GameAssetError('speaker_metadata', 'Invalid English chapter replacement stream')
            try:
                actors, raw = split(self.native.read(stream, 0, length(stream)))
            except FormatError as error:
                raise GameAssetError('speaker_metadata', 'Malformed English actor envelope') from error
            if actors != state.actors:
                raise GameAssetError('speaker_metadata', 'Edited English chapter must keep the original local actor envelope')
            edits[key] = BytesIO(raw)
        self.native.rebuild(source, state.native, edits, output, RPA)
        self.checked(source, index, config)
