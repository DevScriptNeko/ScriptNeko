# SPDX-License-Identifier: GPL-3.0-only
"""Private BUSTAFELLOWS 2018 body/CG sidecars with fixed native pixel spans."""

from collections.abc import Mapping
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from tempfile import SpooledTemporaryFile
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext

from .archive import _aliases, _size, _write, _same
from .bundle_textures import NodeStream, RangeReader
from .bustafellows_textures import BustafellowsTextureProjection, UNITY
from .circus_storage import BLOCK, CONFIG, CircusBundle, Patch
from .freeze import configuration as freeze, mapping as freeze_mapping
from .texture_package import VARIANT as TEXTURE


ARCHIVE = 'vn_unity_container:bustafellows-large-bc7-rgba'
VARIANT = 'bustafellows-unity2018-complete-stream-partition-v1'
MAX_NODE = 2 * 1024**3
CONTEXT = NativePackageContext('und', 'und')


def fail(code, message):
    raise GameAssetError(code, message)


class BustafellowsLargeBundle(CircusBundle):
    def inspect(self, source, config=CONFIG):
        outer = self._inspect(source, config, private_node_limit=MAX_NODE)
        state = outer.state
        if (state.format != 6 or state.flags != 0x43 or any(state.metadata[:16]) or state.header_padding or state.data_padding
                or len(state.nodes) != 2 or not state.blocks):
            fail('variant', 'BUSTAFELLOWS large projection needs a plain UnityFS6 CAB and resource node')
        cab, sidecar = state.nodes
        player, position = self._string(source, 12)
        engine, _ = self._string(source, position)
        if (player != b'5.x.x' or engine != UNITY.encode('ascii') or cab.offset != 0 or cab.flags != 4
                or not re.fullmatch(rb'CAB-[0-9a-f]{32}', cab.name) or sidecar.name != cab.name + b'.resS'
                or sidecar.flags != 0 or cab.size != sidecar.offset or sidecar.offset + sidecar.size != state.expanded
                or sidecar.size <= 256 * 1024**2):
            fail('variant', 'BUSTAFELLOWS large projection requires its exact paired stream layout')
        if any(block.flags != 3 or not 0 < block.expanded <= BLOCK for block in state.blocks):
            fail('variant', 'BUSTAFELLOWS requires bounded independent LZ4HC blocks')
        return outer

    @staticmethod
    def rebuilt_nodes(state, total):
        if total != state.expanded:
            fail('geometry', 'BUSTAFELLOWS large sidecar extent must remain fixed')
        return state.nodes


@dataclass(frozen=True)
class Snapshot:
    outer: ArchiveIndex
    inner: ArchiveIndex


class BustafellowsLargeArchive:
    api_version, version, can_write = 1, '1.0.0', True
    batch_read_api_version = 1
    codec_id = ARCHIVE

    def __init__(self, cancellation=None):
        self.outer = BustafellowsLargeBundle(cancellation)
        self.inner = BustafellowsTextureProjection(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact BUSTAFELLOWS large texture archive variant')

    def streams(self, source, outer):
        reader = RangeReader(source, self.outer, outer)
        return {node.name.decode('ascii'): NodeStream(reader, node) for node in outer.state.nodes}

    def inspect(self, source, config):
        self.validate_config(config)
        outer = self.outer.inspect(source)
        streams = self.streams(source, outer)
        cab, resource = streams
        parameters = {'variant': TEXTURE, 'unity_version': UNITY, 'asset_file': cab, 'resource_files': [resource],
                      'resource_aliases': {f'archive:/{cab}/{resource}': resource, f'archive:/{resource}': resource}}
        inner = self.inner.inspect(streams, parameters, context=CONTEXT)
        classes = inner.state.asset_index.state.records
        members = []
        for member in inner.members:
            layout = member.state.layout
            if (member.state.pixel_file != resource or not layout.stream_path or layout.native_format not in (4, 25)
                    or member.state.tail):
                fail('variant', 'BUSTAFELLOWS requires a separate RGBA32 or BC7 streamed texture')
            name = member.name if layout.native_format == 25 else member.name.removesuffix('.texture2d') + '.raw.texture2d'
            members.append(ArchiveMember(member.key, name, member.size, member.state))
        if len(members) != sum(entry.class_id == 28 for entry in classes) or any(r.class_id not in (28, 142, 213) for r in classes):
            fail('variant', 'The sidecar must contain only the exact admitted texture and sprite associations')
        cursor = 0
        for member in sorted(members, key=lambda entry: entry.state.pixel_offset):
            if member.state.pixel_offset != cursor:
                fail('overlap', 'Native BUSTAFELLOWS texture streams must exactly partition their sidecar')
            cursor += member.state.layout.byte_count
        if not members or cursor != outer.state.nodes[1].size:
            fail('bounds', 'BUSTAFELLOWS streamed textures do not cover the exact sidecar extent')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(outer, inner))

    def checked(self, source, index, config):
        self.validate_config(config)
        if type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot:
            fail('snapshot', 'Expected the original BUSTAFELLOWS large archive index')
        state = index.state.outer.state
        if (_size(source) != state.size or self.outer._read(source, 0, len(state.prefix)) != state.prefix
                or self.outer._read(source, state.metadata_offset, len(state.encoded_metadata)) != state.encoded_metadata):
            fail('conflict', 'BUSTAFELLOWS large texture archive no longer matches the original metadata')
        return state

    def read_member(self, source, index, member_key, output, config):
        self.read_members(source, index, (member_key,), lambda _: nullcontext(output), config)

    def read_members(self, source, index, keys, open_output, config):
        self.checked(source, index, config)
        streams = self.streams(source, index.state.outer)
        for key in keys:
            self.outer._check()
            with open_output(key) as output:
                if _aliases(source, output):
                    fail('stream', 'BUSTAFELLOWS texture output aliases the original native file')
                self.inner.project(streams, index.member(key), output)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config, replacements = freeze(config), freeze_mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'BUSTAFELLOWS native replacement inputs cannot be captured') from error
        state = self.checked(source, index, config)
        self.outer._output(source, output)
        if not replacements:
            self.outer.rebuild_blocks(source, state, (), output)
            return
        fresh = self.inspect(source, config)
        if not _same(fresh, index):
            fail('conflict', 'BUSTAFELLOWS large texture projection changed before export')
        with ExitStack() as stack:
            patches = []
            for key, incoming in replacements.items():
                self.outer._check()
                if _aliases(source, incoming) or _aliases(output, incoming):
                    fail('stream', 'BUSTAFELLOWS replacement must be a separate native stream')
                member = fresh.member(key)
                entry = member.state
                length = len(entry.prefix)
                if (_size(incoming) != member.size or self.outer._read(incoming, 0, length) != entry.prefix):
                    fail('geometry', 'BUSTAFELLOWS replacement must keep native metadata and exact texture extent')
                spool = stack.enter_context(SpooledTemporaryFile(max_size=1024**2))
                for data in self.outer._blocks(incoming, length, entry.layout.byte_count):
                    _write(spool, data)
                start = state.nodes[1].offset + entry.pixel_offset
                patches.append(Patch(start, start + entry.layout.byte_count, spool, 0))
            self.outer.rebuild_blocks(source, state, tuple(sorted(patches, key=lambda p: p.start)), output)
        self.checked(source, index, config)
