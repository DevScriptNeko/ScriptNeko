"""Bounded single-node UnityFS scenario archive projections.

SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import UnityFSArchiveCodec, _aliases, _size, _write
from .bundle_textures import NodeStream, RangeReader
from .extended_bundle import PlainUnityFSArchiveCodec
from .freeze import configuration, mapping
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .snapshot import same
from .naninovel_script import MAX_BODY as NANI_BODY, read_native_trees

VARIANT = 'letter-unity2019-xmlfiles-v1'
MAX_ARCHIVE = 32 * 1024 * 1024


@dataclass(frozen=True)
class Snapshot:
    digest: bytes
    inner_index: ArchiveIndex


class LetterXmlArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = 'vn_unity_container:letter-xml-archive'
    version = '1.0.0'
    can_write = True
    variant = VARIANT
    unity_version = '2019.3.6f1'
    bundle_type = UnityFSArchiveCodec
    max_archive = MAX_ARCHIVE

    def __init__(self, cancellation=None):
        self.bundle = self.bundle_type(cancellation)
        self.inner = SerializedArchiveCodec(cancellation)
        self.bundle_config = {'variant': self.bundle.variant}
        self.serialized_config = {'variant': SERIALIZED, 'unity_version': self.unity_version}

    def validate_config(self, config):
        try:
            cfg = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid scenario archive configuration') from error
        if dict(cfg) != {'variant': self.variant}:
            raise GameAssetError('config', 'Select the exact single-node scenario bundle variant')

    def _capture(self, source):
        size = _size(source)
        if not 1 <= size <= self.max_archive:
            raise GameAssetError('limit', 'Scenario bundle exceeds its physical byte budget')
        original = self.bundle._read(source, 0, size)
        if _size(source) != size:
            raise GameAssetError('conflict', 'Scenario bundle changed during capture')
        return original

    @staticmethod
    def accepts(member):
        return member.state.class_id == 49

    @staticmethod
    def project_member(index, member):
        return ArchiveMember(member.key, member.name, member.size)

    @staticmethod
    def select_node(outer):
        if len(outer.members) != 1:
            raise GameAssetError('variant', 'Scenario bundle requires exactly one serialized node')
        return outer.members[0]

    def _open(self, original):
        source = BytesIO(original)
        outer = self.bundle.inspect(source, self.bundle_config)
        node = self.select_node(outer)
        if not node.name.startswith('CAB-') or node.state.flags != 4 or node.size > self.max_archive:
            raise GameAssetError('variant', 'Unsupported native scenario bundle node')
        native = NodeStream(RangeReader(source, self.bundle, outer), node.state)
        index = self.inner.inspect(native, self.serialized_config)
        members = tuple(
            self.project_member(index, member)
            for member in index.members if self.accepts(member)
        )
        if not members:
            raise GameAssetError('variant', 'Scenario bundle contains no supported native script objects')
        public = ArchiveIndex(self.codec_id, members, Snapshot(sha256(original).digest(), index))
        return public, native, source, outer

    def inspect(self, source, config):
        self.validate_config(config)
        public, _, _, _ = self._open(self._capture(source))
        return public

    def _checked(self, original, index):
        opened = self._open(original)
        if type(index) is not ArchiveIndex or not same(index, opened[0]):
            raise GameAssetError('conflict', 'Scenario bundle or its member index changed')
        return opened

    def read_member(self, source, index, key, output, config):
        self.validate_config(config)
        if _aliases(source, output):
            raise GameAssetError('stream', 'Scenario output must differ from its input')
        public, native, _, _ = self._checked(self._capture(source), index)
        member = public.member(key)
        if member.state:
            self.bundle._emit(output, member.state)
        self.inner.read_member(native, public.state.inner_index, key, output, self.serialized_config)

    def read_members(self, source, index, keys, open_output, config):
        self.validate_config(config)
        public, native, _, _ = self._checked(self._capture(source), index)
        if type(keys) is not tuple or len(keys) > len(public.members) or not callable(open_output):
            raise GameAssetError('contract', 'Scenario archive requires bounded member keys')
        for key in keys:
            public.member(key)
        @contextmanager
        def checked_output(key):
            with open_output(key) as output:
                if _aliases(source, output):
                    raise GameAssetError('stream', 'Scenario output must differ from its input')
                member = public.member(key)
                if member.state:
                    self.bundle._emit(output, member.state)
                yield output

        self.inner.read_members(native, public.state.inner_index, keys, checked_output, self.serialized_config)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        original = self._capture(source)
        public, native, captured, outer = self._checked(original, index)
        try:
            replacements = mapping(replacements, len(public.members))
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid scenario replacement mapping') from error
        if _aliases(source, output):
            raise GameAssetError('stream', 'Scenario output must differ from its input')
        total = native.node.size
        for key, replacement in replacements.items():
            member = public.member(key)
            if _aliases(replacement, source) or _aliases(replacement, output):
                raise GameAssetError('stream', 'Scenario replacement must differ from input and output')
            size = _size(replacement)
            envelope = member.state
            if envelope:
                if not 1 <= size - len(envelope) <= NANI_BODY:
                    raise GameAssetError('limit', 'Naninovel replacement exceeds its native byte budget')
                projected = self.bundle._read(replacement, 0, size)
                if (not projected.startswith(envelope) or _size(replacement) != size
                        or self.bundle._read(replacement, 0, size) != projected):
                    raise GameAssetError('metadata', 'Naninovel native schema changed during replacement')
                replacements[key] = BytesIO(projected[len(envelope):])
                size -= len(envelope)
            total += size + 7
            if total > self.max_archive:
                raise GameAssetError('limit', 'Rebuilt scenario exceeds its native byte budget')
        if replacements:
            changed = BytesIO()
            self.inner.rebuild(native, public.state.inner_index, replacements, changed, self.serialized_config)
            node = self.select_node(outer)
            staged = BytesIO()
            self.bundle.rebuild(captured, outer, {node.key: changed}, staged, self.bundle_config)
            result = staged.getvalue()
            if len(result) > self.max_archive:
                raise GameAssetError('limit', 'Rebuilt scenario exceeds its physical byte budget')
            fresh, _, _, _ = self._open(result)
            if [(m.key, m.name) for m in fresh.members] != [(m.key, m.name) for m in public.members]:
                raise GameAssetError('conflict', 'Scenario rebuild changed its native object identities')
        else:
            result = original
        if self._capture(source) != original:
            raise GameAssetError('conflict', 'Scenario input changed during rebuild')
        for offset in range(0, len(result), 65536):
            self.bundle._check()
            _write(output, result[offset:offset + 65536])


class SeaBedScenarioArchive(LetterXmlArchive):
    codec_id = 'vn_unity_container:seabed-scenario-archive'
    variant = 'seabed-unity2022-scenario-v1'
    unity_version = '2022.1.20f1'
    bundle_type = PlainUnityFSArchiveCodec


class CabSidecarArchive(LetterXmlArchive):
    bundle_type = PlainUnityFSArchiveCodec
    max_archive = 64 * 1024**2

    @staticmethod
    def select_node(outer):
        nodes = tuple(member for member in outer.members if member.state.flags == 4)
        if len(nodes) != 1 or any(
            member is not nodes[0] and (member.state.flags or member.name not in (
                nodes[0].name + '.resS', nodes[0].name + '.resource',
            )) for member in outer.members
        ):
            raise GameAssetError('variant', 'Unsupported native scenario bundle sidecars')
        return nodes[0]


class TinaBookArchive(LetterXmlArchive):
    codec_id = 'vn_unity_container:tina-book-archive'
    variant = 'tina-unity2017-adv-book-v1'
    unity_version = '2017.4.25f1'
    bundle_type = PlainUnityFSArchiveCodec

    @staticmethod
    def accepts(member):
        return member.state.class_id == 114 and member.state.type_id == 1


class NaninovelScriptArchive(LetterXmlArchive):
    codec_id = 'vn_unity_container:naninovel-script-archive'
    variant = 'naninovel-unity2021-script-v1'
    unity_version = '2021.3.40f1'
    bundle_type = PlainUnityFSArchiveCodec

    @staticmethod
    def accepts(member):
        return member.state.class_id == 114

    @staticmethod
    def project_member(index, member):
        schema = read_native_trees(index, member)
        return ArchiveMember(member.key, member.name, member.size + len(schema), schema)

    def _open(self, original):
        opened = super()._open(original)
        if len(opened[0].members) != 1:
            raise GameAssetError('variant', 'Expected one native Naninovel script object')
        return opened
