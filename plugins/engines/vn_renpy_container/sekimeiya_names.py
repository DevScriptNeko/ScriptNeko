# SPDX-License-Identifier: GPL-3.0-only
"""Locally-only projection of source-derived Sekimeiya actor metadata."""
import ast
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError
from .archive import RPA3Python2ArchiveCodec, aliases, length
from .compiled import _frame
from .compiled_editable import EditableCompiledRpycLiterals
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .large_rpyc_adapter import LargeCandidate, VARIANT_V2

ARCHIVE_ID = 'vn_renpy_container:sekimeiya-rpa-speakers'
NATIVE_CONFIG = {'variant': 'rpa-3.0-python2-single-segment-v1'}
ARCHIVE_CONFIG = {'variant': 'sekimeiya-compiled-speakers-v1'}
DIALECT = 'rpyc-7.4.4.1439-unlocked-literals-v1'
DECLARATION = 'scripts/setup_characters.rpyc'
DECLARATION_PIN = 'ccc3e204d43db5cba59a0a760b6bd3728075749424d9b1b9e88891a0f84ecaf5'
DOCUMENTS = frozenset({'script.rpyc', 'tips.rpyc'})
MAGIC = b'SNSEKCH\x01'
MAX_DECLARATION = 65536
MAX_DOCUMENT = 32 * 1024**2


def assignments(nodes):
    for item in nodes:
        if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
            yield item.targets[0].id, item.value
        elif isinstance(item, ast.If):
            yield from assignments(item.body)
            yield from assignments(item.orelse)


def named_call(node, name):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name and bool(node.args)


def literal(node):
    if named_call(node, '_') and len(node.args) == 1 and not node.keywords:
        node = node.args[0]
    if isinstance(node, ast.Constant) and type(node.value) is str and 0 < len(node.value) <= 80:
        return node.value
    return None


def actor_names(raw, cancellation):
    if not 1 <= len(raw) <= MAX_DECLARATION or sha256(raw).hexdigest() != DECLARATION_PIN:
        raise FormatError('source_fingerprint', 'Sekimeiya actor declaration differs from the verified source')
    graph = parse_graph(_frame(raw, DIALECT).payload, cancellation, symbolic_items=True, ascii_int=True)
    tables = []
    for ident, node in enumerate(graph.nodes):
        if node.state is None or symbol(graph, ident) != ('renpy.ast', 'PyCode'):
            continue
        state = graph.nodes[node.state]
        if state.kind != 'tuple' or len(state.children) != 4:
            continue
        source = graph.nodes[state.children[1]]
        if source.kind == 'unicode' and 'NVLCharacter2(' in source.value and len(source.value) <= MAX_DECLARATION:
            tables.extend(assignments(ast.parse(source.value).body))
    definitions = {}
    seen = Counter(key for key, _ in tables)
    for key, value in tables:
        if key.startswith('chr_') and seen[key] == 1 and named_call(value, 'CharacterData'):
            name = literal(value.args[0])
            if name is not None:
                definitions[key] = name
    names = {}
    for key, value in tables:
        if seen[key] != 1 or not named_call(value, 'NVLCharacter2'):
            continue
        entry = value.args[0]
        name = definitions.get(entry.id) if isinstance(entry, ast.Name) else (
            literal(entry.args[0]) if named_call(entry, 'CharacterData') else None)
        if name is not None:
            names[key] = name
    if len(names) != 64:
        raise FormatError('variant', 'Sekimeiya actor definition count differs')
    return names


def split(raw):
    if type(raw) is not bytes or not raw.startswith(MAGIC) or not len(MAGIC) + 4 < len(raw) <= MAX_DOCUMENT:
        raise FormatError('variant', 'Expected the bounded Sekimeiya local archive projection')
    size = struct.unpack_from('<I', raw, len(MAGIC))[0]
    begin = len(MAGIC) + 4
    if not 1 <= size <= MAX_DECLARATION or begin + size >= len(raw):
        raise FormatError('variant', 'Invalid Sekimeiya actor declaration extent')
    return raw[begin:begin + size], raw[begin + size:]


@dataclass(frozen=True, slots=True)
class ArchiveState:
    native: ArchiveIndex
    declaration: bytes


class SekimeiyaSpeakerArchive:
    api_version = 1
    version = '1.0.0'
    codec_id = ARCHIVE_ID
    can_write = True

    def __init__(self, cancellation=None):
        self.native = RPA3Python2ArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != ARCHIVE_CONFIG:
            raise GameAssetError('config', 'Select the exact Sekimeiya script archive projection')

    def inspect(self, source, config):
        self.validate_config(config)
        native = self.native.inspect(source, NATIVE_CONFIG)
        declaration = next((m for m in native.members if m.name == DECLARATION), None)
        if declaration is None or not 1 <= declaration.size <= MAX_DECLARATION:
            raise GameAssetError('sources', 'Expected the exact Sekimeiya native declaration member')
        output = BytesIO()
        self.native.read_member(source, native, declaration.key, output, NATIVE_CONFIG)
        raw = output.getvalue()
        if sha256(raw).hexdigest() != DECLARATION_PIN:
            raise GameAssetError('source_fingerprint', 'Sekimeiya native actor declarations differ')
        views = tuple(ArchiveMember(m.key, m.name, m.size + len(MAGIC) + 4 + len(raw), m.state)
                      if m.name in DOCUMENTS else m for m in native.members)
        if sum(m.name in DOCUMENTS for m in views) != len(DOCUMENTS):
            raise GameAssetError('sources', 'Sekimeiya requires both exact narrative members')
        return ArchiveIndex(self.codec_id, views, ArchiveState(native, raw))

    def checked(self, source, index, config):
        current = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or type(index.state) is not ArchiveState or index != current
                or index.state.declaration != current.state.declaration
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('snapshot', 'Sekimeiya archive projection changed')
        self.native.checked(source, index.state.native, NATIVE_CONFIG)
        return current

    def read_member(self, source, index, key, output, config):
        fresh = self.checked(source, index, config)
        member = fresh.member(key)
        if member.name not in DOCUMENTS:
            return self.native.read_member(source, fresh.state.native, key, output, NATIVE_CONFIG)
        self.native.output(source, output)
        prefix = MAGIC + struct.pack('<I', len(fresh.state.declaration)) + fresh.state.declaration
        self.native.write(output, prefix)
        raw = BytesIO()
        self.native.read_member(source, fresh.state.native, key, raw, NATIVE_CONFIG)
        raw.seek(0)
        while block := raw.read(65536):
            self.native.write(output, block)

    def rebuild(self, source, index, replacements, output, config):
        fresh = self.checked(source, index, config)
        if not isinstance(replacements, Mapping) or len(replacements) > len(fresh.members):
            raise GameAssetError('mapping', 'Expected bounded Sekimeiya archive replacements')
        captured = {}
        for key, stream in replacements.items():
            member = fresh.member(key)
            if (member.name == DECLARATION or member.name == DECLARATION[:-1]
                    or aliases(stream, source) or aliases(stream, output)):
                raise GameAssetError('metadata', 'Sekimeiya declaration and stream identity are immutable')
            if member.name not in DOCUMENTS:
                captured[key] = stream
                continue
            size = length(stream)
            if not 1 <= size <= MAX_DOCUMENT:
                raise GameAssetError('limit', 'Sekimeiya native projection exceeds its byte bound')
            try:
                raw, native = split(self.native.read(stream, 0, size))
            except FormatError as exc:
                raise GameAssetError('variant', 'Invalid Sekimeiya native actor projection') from exc
            if raw != fresh.state.declaration:
                raise GameAssetError('metadata', 'Sekimeiya native declaration cannot be replaced')
            captured[key] = BytesIO(native)
        self.checked(source, index, config)
        result = self.native.rebuild(source, fresh.state.native, captured, output, NATIVE_CONFIG)
        self.checked(source, index, config)
        return result


class SekimeiyaNamed:
    api_version = 1
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self.parent = self.adapter(self.cancellation)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': self.variant}:
            raise FormatError('config', 'Select the exact Sekimeiya narrative variant')

    def _with_cancellation(self, cancellation):
        if callable(getattr(cancellation, 'check', None)):
            return type(self)(cancellation)
        if callable(cancellation):
            return type(self)(Cancellation(cancellation))
        raise FormatError('contract', 'Cancellation must be a checker or predicate')

    def parse_with_cancellation(self, raw, config, cancellation):
        return self._with_cancellation(cancellation).parse(raw, config)

    def render_with_cancellation(self, document, translations, config, cancellation):
        return self._with_cancellation(cancellation).render(document, translations, config)

    def project(self, parent, raw, names):
        repeated = Counter(names.values())
        labels = {alias: name + ' [' + alias + ']' if repeated[name] > 1 else name for alias, name in names.items()}
        units = tuple(replace(u, speaker=labels.get(u.speaker, u.speaker)) for u in parent.units)
        return Document(self.format_id, raw, units, sha256(raw).hexdigest(), parent.diagnostics)

    def parse(self, raw, config):
        self.validate_config(config)
        declaration, native = split(raw)
        names = actor_names(declaration, self.cancellation)
        document = self.parent.parse(native, {'variant': self.variant})
        return self.project(document, raw, names)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('snapshot', 'Expected original Sekimeiya native document')
        declaration, native = split(document.raw)
        parent = self.parent.parse(native, {'variant': self.variant})
        if document != self.project(parent, document.raw, actor_names(declaration, self.cancellation)):
            raise FormatError('snapshot', 'Sekimeiya actor projection changed')
        result = self.parent.render(parent, translations, {'variant': self.variant})
        return document.raw[:len(document.raw) - len(native)] + result


class SekimeiyaNamedTips(SekimeiyaNamed):
    format_id = 'vn_renpy_container:sekimeiya-tips-speaker-names'
    adapter = EditableCompiledRpycLiterals
    variant = DIALECT


class SekimeiyaNamedStory(SekimeiyaNamed):
    format_id = 'vn_renpy_container:sekimeiya-story-speaker-names'
    adapter = LargeCandidate
    variant = VARIANT_V2





