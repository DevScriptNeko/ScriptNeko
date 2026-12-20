# SPDX-License-Identifier: GPL-3.0-only
"""Inline scene texture views for independently bounded Oxenfree LZMA bundles."""

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext

from .archive import _aliases, _size, _same, _write
from .bundle_textures import NodeStream
from .freeze import configuration as freeze, mapping as freeze_mapping
from .oxenfree_assets import OxenfreeTextureLayout, OxenfreeTextureProjection
from .oxenfree_scene_storage import OxenfreeSceneBundle, UNITY
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .texture_package import VARIANT as TEXTURE


ARCHIVE = 'vn_unity_container:oxenfree-large-scene-textures'
VARIANT = 'oxenfree-unity6-lzma-inline-empty-stream-v1'
SIDECAR = 'oxenfree-unity6-lzma-paired-sidecar-v1'
SERIAL_CONFIG = {'variant': SERIALIZED, 'unity_version': UNITY}
CONTEXT = NativePackageContext('und', 'und')
SUFFIX = {1: 'alpha', 3: 'raw', 4: 'raw', 5: 'raw', 14: 'raw', 10: 'bc1', 12: 'bc3', 25: 'bc7'}


def fail(code, message):
    raise GameAssetError(code, message)


class Reader:
    def __init__(self, source, codec):
        self.source, self.codec = source, codec

    def read(self, start, count):
        return self.codec._read(self.source, start, count)


@dataclass(frozen=True)
class View:
    pixel_start: int
    layout: object
    prefix: bytes


@dataclass(frozen=True)
class Snapshot:
    outer: ArchiveIndex
    metadata_digest: bytes
    variant: str


class OxenfreeLargeSceneArchive:
    api_version, version, can_write = 1, '1.0.0', True
    batch_read_api_version = 1
    codec_id = ARCHIVE

    def __init__(self, cancellation=None):
        self.outer = OxenfreeSceneBundle(cancellation)
        self.serialized = SerializedArchiveCodec(cancellation)
        self.projection = OxenfreeTextureProjection(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant'} or config['variant'] not in (VARIANT, SIDECAR):
            fail('config', 'Select an exact Oxenfree large scene projection')

    def collect(self, source, outer, variant=VARIANT):
        if variant == SIDECAR:
            return self.collect_sidecar(source, outer)
        reader = Reader(source, self.outer)
        members, metadata = [], sha256()
        for node in outer.state.nodes:
            if node.flags != 4:
                continue
            stream = NodeStream(reader, node)
            index = self.serialized.inspect(stream, SERIAL_CONFIG)
            metadata.update(index.state.prefix)
            for member in index.members:
                if member.state.class_id != 28:
                    continue
                self.outer._check()
                position = index.state.data_offset + member.state.relative_offset
                head = self.serialized.read(stream, position, min(member.size, 73728))
                try:
                    layout = OxenfreeTextureLayout.describe_texture(head, UNITY, member.size)
                except GameAssetError:
                    continue
                if layout.stream_path or layout.native_format not in SUFFIX:
                    continue
                length = layout.pixel_offset + layout.byte_count
                count = member.size - length
                if count not in (16, 17, 18, 19) or any(self.serialized.read(stream, position + length, count)):
                    continue
                name = member.name.removesuffix('.texture2d') + '.' + SUFFIX[layout.native_format] + '.texture2d'
                key = f'node-{node.ordinal:06d}-{member.key}'
                metadata.update(layout.prefix)
                members.append(ArchiveMember(key, f'node-{node.ordinal:06d}/{name}', length,
                                             View(node.offset + position + layout.pixel_offset, layout, layout.prefix)))
        if not members:
            fail('variant', 'Oxenfree scene has no qualified inline textures')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(outer, metadata.digest(), VARIANT))

    def collect_sidecar(self, source, outer):
        nodes = outer.state.nodes
        if (len(nodes) != 3 or tuple(n.flags for n in nodes) != (4, 0, 0)
                or nodes[1].name != nodes[0].name + b'.resS' or nodes[2].name != nodes[0].name + b'.resource'):
            fail('variant', 'Oxenfree streamed texture CAB requires its exact paired resource nodes')
        cab, resource, _ = (n.name.decode('ascii') for n in nodes)
        reader = Reader(source, self.outer)
        streams = {name: NodeStream(reader, node) for name, node in zip((cab, resource), nodes[:2], strict=True)}
        params = {'variant': TEXTURE, 'asset_file': cab, 'unity_version': UNITY, 'resource_files': [resource],
                  'resource_aliases': {f'archive:/{cab}/{resource}': resource, f'archive:/{resource}': resource}}
        inner = self.projection.inspect(streams, params, context=CONTEXT)
        asset = inner.state.asset_index
        admitted = {member.key for member in inner.members}
        for member in asset.members:
            if member.key not in admitted:
                start = asset.state.data_offset + member.state.relative_offset
                body = self.serialized.read(streams[cab], start, member.size)
                if b'.resS' in body:
                    fail('variant', 'An unrelated CAB object references the texture resource')
        projected = []
        for m in inner.members:
            entry = m.state
            if entry.pixel_file != resource or not entry.layout.stream_path or entry.tail:
                fail('variant', 'Oxenfree streamed texture must point into its one pinned resource')
            name = m.name.removesuffix('.texture2d').removesuffix('.bc1').removesuffix('.bc3').removesuffix('.bc7')
            family = SUFFIX[entry.layout.native_format]
            projected.append(ArchiveMember(m.key, f'{name}.{family}.texture2d', m.size,
                                           View(nodes[1].offset + entry.pixel_offset, entry.layout, entry.prefix)))
        cursor = nodes[1].offset
        for m in sorted(projected, key=lambda member: member.state.pixel_start):
            start = m.state.pixel_start
            if not 0 <= start - cursor <= 15 or any(self.outer._read(source, cursor, start - cursor)):
                fail('overlap', 'Oxenfree texture resource has aliased or nonempty unowned bytes')
            cursor = start + m.state.layout.byte_count
        if not projected or cursor != nodes[1].offset + nodes[1].size:
            fail('bounds', 'Oxenfree streamed textures must cover their resource node')
        digest = sha256(asset.state.prefix).digest()
        return ArchiveIndex(self.codec_id, tuple(projected), Snapshot(outer, digest, SIDECAR))

    def inspect(self, source, config):
        self.validate_config(config)
        outer = self.outer.inspect(source)
        with self.outer.expanded(source, outer) as expanded:
            return self.collect(expanded, outer, config['variant'])

    def checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot
                or index.state.variant != config['variant']):
            fail('snapshot', 'Expected the original Oxenfree scene asset index')
        s = index.state.outer.state
        if (_size(source) != s.size or self.outer._read(source, 0, len(s.prefix)) != s.prefix
                or self.outer._read(source, s.metadata_offset, len(s.encoded_metadata)) != s.encoded_metadata):
            fail('conflict', 'Oxenfree scene archive metadata changed after indexing')
        return index.state.outer

    def read_member(self, source, index, key, output, config):
        self.read_members(source, index, (key,), lambda _: nullcontext(output), config)

    def read_members(self, source, index, keys, open_output, config):
        outer = self.checked(source, index, config)
        with self.outer.expanded(source, outer) as expanded:
            current = self.collect(expanded, outer, config['variant'])
            if not _same(current, index):
                fail('conflict', 'Oxenfree inline scene texture projection changed')
            for key in keys:
                member = current.member(key)
                layout = member.state.layout
                with open_output(key) as output:
                    if _aliases(source, output):
                        fail('stream', 'Oxenfree texture output aliases the native input')
                    _write(output, member.state.prefix)
                    for raw in self.outer._blocks(expanded, member.state.pixel_start, layout.byte_count):
                        _write(output, raw)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config, replacements = freeze(config), freeze_mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Oxenfree native replacement inputs cannot be captured') from error
        outer = self.checked(source, index, config)
        self.outer._output(source, output)
        if not replacements:
            for raw in self.outer._blocks(source, 0, outer.state.size):
                _write(output, raw)
            return
        with self.outer.expanded(source, outer) as expanded:
            fresh = self.collect(expanded, outer, config['variant'])
            if not _same(fresh, index):
                fail('conflict', 'Oxenfree inline scene projection changed before export')
            changed = False
            for key, incoming in replacements.items():
                self.outer._check()
                if _aliases(source, incoming) or _aliases(output, incoming):
                    fail('stream', 'Oxenfree texture replacement must be a separate stream')
                member = fresh.member(key)
                layout = member.state.layout
                prefix = member.state.prefix
                size = len(prefix)
                if _size(incoming) != member.size or self.outer._read(incoming, 0, size) != prefix:
                    fail('geometry', 'Oxenfree texture replacement must keep its exact geometry and metadata')
                at = member.state.pixel_start
                for raw in self.outer._blocks(incoming, size, layout.byte_count):
                    if self.outer._read(expanded, at, len(raw)) != raw:
                        expanded.seek(at)
                        _write(expanded, raw)
                        changed = True
                    at += len(raw)
            if changed:
                self.outer.write_scene(source, outer, expanded, output)
            else:
                for raw in self.outer._blocks(source, 0, outer.state.size):
                    _write(output, raw)
        self.checked(source, index, config)
