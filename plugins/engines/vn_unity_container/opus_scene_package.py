"""OPUS exact native scene groups with a shared actor index.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativeFile, NativePackageContext

from .archive import _aliases, _size, _write
from .coffee2_stream_package import OpusNativePackage, TextRecord
from .freeze import configuration, mapping
from .snapshot import same

VARIANT = 'opus-unity2020-linked-scene-groups-v1'
MAX_FILES = 128
MAX_GROUPS = 64
SCENE = re.compile(r'OPUS Echo of Starsong_Data/sharedassets[0-9]{1,3}\.assets')


@dataclass(frozen=True)
class Member:
    group: int
    native: ArchiveMember


@dataclass(frozen=True)
class Snapshot:
    groups: tuple
    files: tuple


def fail(code, message):
    raise GameAssetError(code, message)


class OpusScenePackage:
    api_version = 2
    version = '1.0.0'
    codec_id = 'vn_unity_container:opus-linked-scene-groups'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.leaf = OpusNativePackage(cancellation)

    def params(self, value):
        try:
            config = configuration(value)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid OPUS scene package configuration') from error
        if set(config) != {'variant', 'groups', 'scene_files'} or config['variant'] != VARIANT:
            fail('config', 'Select the exact OPUS linked-scene variant')
        groups, scene_files = config['groups'], config['scene_files']
        if (type(groups) is not tuple or not 1 <= len(groups) <= MAX_GROUPS
                or type(scene_files) is not tuple or not 1 <= len(scene_files) <= MAX_GROUPS
                or any(type(name) is not str or not SCENE.fullmatch(name) for name in scene_files)
                or len(scene_files) != len(set(scene_files))):
            fail('config', 'OPUS scene groups exceed their explicit bounds')
        names = []
        for group in groups:
            self.leaf.validate_config(group)
            names.extend((group['asset_file'], *group['resource_files']))
        primary = [i for i, group in enumerate(groups) if group['text_members']]
        if len(primary) != 1 or groups[primary[0]]['asset_file'] not in scene_files:
            fail('config', 'OPUS scene group requires one primary story table')
        for name in set(scene_files) - set(names):
            NativeFile(name)
            names.append(name)
        if len(names) > MAX_FILES or len(names) != len({name.casefold() for name in names}):
            fail('config', 'OPUS physical files collide or exceed their count limit')
        return groups, scene_files, primary[0], frozenset(names)

    def validate_config(self, config):
        self.params(config)

    def validate_context(self, config, *, context):
        self.params(config)
        if type(context) is not NativePackageContext:
            fail('context', 'OPUS linked scene package requires host language context')

    def inputs(self, sources, params):
        try:
            sources = mapping(sources, MAX_FILES)
        except ValueError as error:
            raise GameAssetError('sources', 'Invalid OPUS scene source mapping') from error
        if set(sources) != params[3]:
            fail('sources', 'Select the exact OPUS scene source set')
        streams = tuple(sources.values())
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i+1:]):
            fail('stream', 'OPUS physical sources must be independent')
        return sources

    @staticmethod
    def streams(sources, group):
        return {name: sources[name] for name in (group['asset_file'], *group['resource_files'])}

    def inspect(self, sources, config, *, context):
        params = self.params(config)
        return self._inspect(self.inputs(sources, params), params, context)

    def _inspect(self, sources, params, context):
        groups, scene_files, primary, _ = params
        leaves = tuple(self.leaf.inspect(self.streams(sources, group), group, context=context) for group in groups)
        facts = {name: (size, digest) for leaf in leaves for name, size, digest in leaf.state.files}
        scene_indexes = {group['asset_file']: leaf.state.asset_index for group, leaf in zip(groups, leaves, strict=True)}
        main = groups[primary]
        extra = []
        for name in scene_files:
            if name == main['asset_file']:
                continue
            stream = sources[name]
            if name not in facts:
                facts[name] = self.leaf.witness(stream)
            native = scene_indexes.get(name)
            if native is None:
                native = self.leaf.serialized.inspect(stream, self.leaf.serialized_config(main))
            extra.append((stream, native))
        full = self.leaf.attach_speakers(self.streams(sources, main), leaves[primary], tuple(extra))
        members = []
        for i, leaf in enumerate(leaves):
            for native in (full if i == primary else leaf).members:
                prefix = f'g{i:03d}'
                members.append(ArchiveMember(f'{prefix}-{native.key}', f'{prefix}/{native.name}',
                                             native.size, Member(i, native)))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(leaves, tuple(sorted(facts.items()))))

    def checked(self, sources, index, params, context):
        fresh = self._inspect(sources, params, context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('conflict', 'OPUS native scene package changed')
        return fresh

    def project(self, sources, member, output):
        if any(_aliases(stream, output) for stream in sources.values()):
            fail('stream', 'OPUS output must differ from all sources')
        self.leaf.project(sources, member.state.native, output)

    def read_member(self, sources, index, key, output, config, *, context):
        params = self.params(config)
        sources = self.inputs(sources, params)
        fresh = self.checked(sources, index, params, context)
        self.project(sources, fresh.member(key), output)
        self.checked(sources, index, params, context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        params = self.params(config)
        sources = self.inputs(sources, params)
        fresh = self.checked(sources, index, params, context)
        if (type(keys) is not tuple or len(keys) > len(fresh.members)
                or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)
                or not callable(open_output)):
            fail('contract', 'OPUS scene batch requires unique bounded keys')
        for key in keys:
            with open_output(key) as output:
                self.project(sources, fresh.member(key), output)
        self.checked(sources, index, params, context)

    def copy(self, source, output, fact):
        size, expected = fact
        digest = sha256()
        for block in self.leaf.serialized.blocks(source, 0, size):
            digest.update(block)
            _write(output, block)
        if digest.digest() != expected or _size(source) != size:
            fail('conflict', 'Copied OPUS source changed')

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        params = self.params(config)
        sources = self.inputs(sources, params)
        fresh = self.checked(sources, index, params, context)
        try:
            replacements, outputs = mapping(replacements, len(fresh.members)), mapping(outputs, MAX_FILES)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid OPUS scene output mapping') from error
        if set(outputs) != set(sources):
            fail('sources', 'OPUS scene outputs must match the exact input set')
        sinks = tuple(outputs.values())
        if (any(_aliases(a, b) for i, a in enumerate(sinks) for b in sinks[i+1:])
                or any(_aliases(source, sink) for source in sources.values() for sink in sinks)
                or any(_size(sink) != 0 for sink in sinks)):
            fail('stream', 'OPUS scene outputs must be empty independent streams')
        changes = {}
        for key, stream in replacements.items():
            entry = fresh.member(key).state
            if any(_aliases(stream, source) for source in (*sources.values(), *sinks)):
                fail('stream', 'OPUS replacements must use independent streams')
            native = entry.native
            state = native.state
            if type(state) is TextRecord:
                size = _size(stream)
                if not len(state.envelope) + 8 <= size <= 6 * 1024**2:
                    fail('limit', 'OPUS story replacement exceeds its byte budget')
                body = self.leaf.serialized.read(stream, 0, size)
                if (not body.startswith(state.envelope) or _size(stream) != size
                        or self.leaf.serialized.read(stream, 0, size) != body):
                    fail('metadata', 'OPUS linked actor metadata changed during replacement')
                own = fresh.state.groups[entry.group].member(native.key).state.envelope
                stream = BytesIO(own + body[len(state.envelope):])
            changes.setdefault(entry.group, {})[native.key] = stream

        groups = params[0]
        copied = set()
        for i, changeset in changes.items():
            group = groups[i]
            source_group, output_group = self.streams(sources, group), self.streams(outputs, group)
            self.leaf.rebuild(source_group, fresh.state.groups[i], changeset, output_group, group, context=context)
            copied.update(source_group)
        for name, fact in fresh.state.files:
            if name not in copied:
                self.copy(sources[name], outputs[name], fact)
        self.checked(sources, index, params, context)
