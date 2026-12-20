# SPDX-License-Identifier: GPL-3.0-only
"""One physical SerializedFile/resS group, disjoint explicit image families."""
from collections.abc import Mapping
from hashlib import sha256
from pathlib import PurePosixPath
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativeFile
from .archive import _size
from .archive import _aliases, _write
from .texture_package import SerializedTexturePackageCodec, TextureRecord, Snapshot
from .exact_textures import VERSIONS, MAX_BYTES, describe, family_of
from .freeze import mapping as capture_mapping, configuration as capture_configuration

VARIANT = 'serialized-mixed-raw-bc1-bc3-two-labels-ress-append-v1'
MAX_SOURCE, MAX_GROUP = 256 * 1024**2, 512 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


class MixedSerializedTexturePackageCodec(SerializedTexturePackageCodec):
    codec_id = 'vn_unity_container:serialized-mixed-textures'
    version = '1.1.0'

    @staticmethod
    def validate_config(config):
        try:
            safe = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Mixed texture package configuration cannot be captured') from error
        required = {'variant', 'unity_version', 'asset_file', 'resource_files'}
        if (not required <= set(safe) <= required | {'resource_aliases'} or safe['variant'] != VARIANT
                or safe['unity_version'] not in VERSIONS or type(safe['asset_file']) is not str
                or type(safe['resource_files']) is not tuple or not 0 <= len(safe['resource_files']) <= 16):
            fail('config', 'Pin one explicit player label and exact SerializedFile/resource group')
        names = [safe['asset_file'], *safe['resource_files']]
        for name in names:
            NativeFile(name)
        if (len(names) != len({name.casefold() for name in names})
                or len({PurePosixPath(name).name.casefold() for name in safe['resource_files']}) != len(safe['resource_files'])):
            fail('config', 'Resource sidecar basenames must be unique and unambiguous')
        aliases = safe.get('resource_aliases', {})
        if (not isinstance(aliases, Mapping) or len(aliases) > 64
                or any(type(key) is not str or not 1 <= len(key) <= 4096 or type(value) is not str
                       or value not in safe['resource_files'] for key, value in aliases.items())):
            fail('config', 'Resource aliases may select only exact host-supplied sidecar names')

    def witness(self, stream):
        size, result = _size(stream), sha256()
        if not 0 <= size <= MAX_SOURCE:
            fail('limit', 'Explicit mixed texture native source exceeds256MiB')
        for block in self.serialized.blocks(stream, 0, size):
            result.update(block)
        if _size(stream) != size:
            fail('conflict', 'Native texture source size changed during snapshot capture')
        return size, result.digest()

    def inspect(self, sources, config, *, context):
        try:
            config, sources = capture_configuration(config), capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Mixed texture native inputs cannot be captured') from error
        self.inputs(sources, config, context)
        if any(_size(source) > MAX_SOURCE for source in sources.values()) or sum(_size(source) for source in sources.values()) > MAX_GROUP:
            fail('limit', 'Explicit mixed texture native group exceeds512MiB or an individual source cap')
        asset = config['asset_file']
        stream = sources[asset]
        index = self.serialized.inspect(stream, self.serialized_config(config))
        files = tuple((name, *self.witness(sources[name])) for name in sorted(sources))
        resources = {PurePosixPath(name).name: name for name in config['resource_files']}
        members = []
        for original in index.members:
            if original.state.class_id != 28:
                continue
            self.serialized.check()
            record = original.state
            base = index.state.data_offset + record.relative_offset
            prefix = self.serialized.read(stream, base, min(record.size, 73728))
            try:
                layout = describe(prefix, config['unity_version'], record.size)
            except GameAssetError as error:
                if error.code not in {'variant', 'bounds', 'metadata', 'limit'}:
                    raise
                continue
            family = family_of(layout.native_format)
            if layout.stream_path:
                path, aliases = PurePosixPath(layout.stream_path), config.get('resource_aliases', {})
                if layout.stream_path in aliases:
                    pixel_file = aliases[layout.stream_path]
                elif (not path.is_absolute() and '..' not in path.parts and ':' not in layout.stream_path
                        and '\\' not in layout.stream_path and path.name in resources):
                    pixel_file = resources[path.name]
                else:
                    continue
                pixel_offset = layout.stream_offset
                if pixel_offset + layout.byte_count > _size(sources[pixel_file]):
                    fail('bounds', 'Mixed texture pixels exceed their exact pinned sidecar')
                remaining = record.size - layout.metadata_end
                if not 0 <= remaining <= 7 or any(self.serialized.read(stream, base + layout.metadata_end, remaining)):
                    continue
                projected_prefix = bytearray(layout.prefix)
                struct.pack_into('<i', projected_prefix, len(projected_prefix) - 4, layout.byte_count)
                # A private normalized image envelope, not native streamed wire.
                projected_prefix, tail = bytes(projected_prefix), bytes(12)
            else:
                pixel_file, pixel_offset = asset, base + layout.pixel_offset
                remaining = record.size - layout.pixel_offset - layout.byte_count
                if remaining != 12:
                    continue
                tail = self.serialized.read(stream, pixel_offset + layout.byte_count, remaining)
                if any(tail):
                    continue
                projected_prefix = layout.prefix
            if len(projected_prefix) + layout.byte_count + len(tail) > MAX_BYTES:
                continue
            state = TextureRecord(original.key, layout, pixel_file, pixel_offset, projected_prefix, tail)
            members.append(ArchiveMember(f'{family}/{original.key}', f'{family}/{original.name}',
                len(projected_prefix) + layout.byte_count + len(tail), state))
        # Preserve source and directory closure across all descriptor reads.
        if files != tuple((name, *self.witness(sources[name])) for name in sorted(sources)):
            fail('conflict', 'Native package bytes changed during texture projection')
        repeated = self.serialized.inspect(stream, self.serialized_config(config))
        from .snapshot import same
        if not same(index, repeated):
            fail('conflict', 'Native SerializedFile directory changed during texture projection')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(index, files))

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        from io import BytesIO
        try:
            config = capture_configuration(config)
            sources, outputs = capture_mapping(sources, 17), capture_mapping(outputs, 17)
            replacements = capture_mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Mixed native stream rebuild inputs cannot be captured') from error
        fresh = self.checked(sources, index, config, context)
        if set(outputs) != set(sources) or len(replacements) > len(fresh.members):
            fail('sources', 'Mixed rebuild requires the exact complete output group')
        output_values = list(outputs.values())
        if (any(_aliases(source, output) for source in sources.values() for output in output_values)
                or any(_aliases(a, b) for i, a in enumerate(output_values) for b in output_values[i + 1:])):
            fail('stream', 'Mixed native outputs must differ from every input and each other')
        for output in output_values:
            try:
                output.seek(0, 2)
                if output.tell() != 0:
                    fail('stream', 'Mixed native output streams must be empty')
            except AttributeError:
                pass
        asset = config['asset_file']
        object_changes, resource_parts = {}, {name: [] for name in config['resource_files']}
        resource_sizes = {name: _size(sources[name]) for name in config['resource_files']}
        captured_amount = 0
        for key, incoming in replacements.items():
            member = fresh.member(key)
            if any(_aliases(incoming, stream) for stream in [*sources.values(), *output_values]):
                fail('stream', 'A mixed native replacement cannot alias an input or output')
            if _size(incoming) != member.size:
                fail('geometry', 'Mixed normalized replacement retains its complete exact geometry')
            captured_amount += member.size
            if captured_amount > 256 * 1024**2:
                fail('limit', 'Mixed native replacement batch exceeds256MiB')
            raw = self.serialized.read(incoming, 0, member.size)
            repeated = self.serialized.read(incoming, 0, member.size)
            if raw != repeated or _size(incoming) != member.size:
                fail('conflict', 'Mixed normalized replacement changed during capture')
            entry = member.state
            if not raw.startswith(entry.prefix) or not raw.endswith(entry.tail):
                fail('metadata', 'Mixed normalized replacement changed its native metadata or suffix')
            baseline = BytesIO()
            self.project(sources, member, baseline)
            unchanged = raw == baseline.getvalue()
            del repeated, baseline
            if unchanged:
                continue
            if not entry.layout.stream_path:
                object_changes[entry.object_key] = BytesIO(raw)
                continue
            # Keep native StreamingInfo and every opaque descriptor field.
            # Only its known uint32 resource offset changes. The normalized
            # inline wrapper is never copied into a streamed game object.
            resource = entry.pixel_file
            if resource not in resource_parts:
                fail('sources', 'Streamed texture must select a declared resource sidecar')
            count, cursor = entry.layout.byte_count, resource_sizes[resource]
            padding = (-cursor) % 4
            offset = cursor + padding
            if offset > 0xFFFFFFFF or offset + count > MAX_SOURCE:
                fail('limit', 'Appended texture payload exceeds its uint32 or source byte bound')
            pixels = raw[len(entry.prefix):len(raw) - len(entry.tail)]
            if len(pixels) != count:
                fail('geometry', 'Normalized mip payload differs from the native stream size')
            original = fresh.state.asset_index.member(entry.object_key)
            native = bytearray(self.serialized.read(sources[asset], fresh.state.asset_index.state.data_offset
                + original.state.relative_offset, original.size))
            if native[:entry.layout.pixel_offset] != entry.layout.prefix:
                fail('conflict', 'Streamed native descriptor prefix changed')
            if struct.unpack_from('<II', native, entry.layout.pixel_offset) != (entry.layout.stream_offset, count):
                fail('metadata', 'Streamed native descriptor no longer has the expected uint32 range')
            struct.pack_into('<I', native, entry.layout.pixel_offset, offset)
            resource_parts[resource].append((padding, pixels))
            resource_sizes[resource] = offset + count
            object_changes[entry.object_key] = BytesIO(bytes(native))
        # Bound every future file/group before the first output byte is written.
        asset_size = _size(sources[asset])
        asset_cursor = asset_size - fresh.state.asset_index.state.data_offset
        for member in fresh.state.asset_index.members:
            if member.key in object_changes:
                asset_cursor += (-asset_cursor) % 8 + _size(object_changes[member.key])
        asset_output_size = fresh.state.asset_index.state.data_offset + asset_cursor
        if asset_output_size > MAX_SOURCE or asset_output_size + sum(resource_sizes.values()) > MAX_GROUP:
            fail('limit', 'Complete appended mixed native output exceeds source/group limits')
        self.checked(sources, index, config, context)
        self.serialized.rebuild(sources[asset], fresh.state.asset_index, object_changes,
            outputs[asset], self.serialized_config(config))
        expected_files = {name: (size, digest) for name, size, digest in fresh.state.files}
        for name in config['resource_files']:
            prefix_hash, prefix_size = sha256(), 0
            expected_size, expected_hash = expected_files[name]
            for body in self.serialized.blocks(sources[name], 0, expected_size):
                # Hash the immutable bytes actually submitted to the sink, not
                # a later source reread that could miss a temporary ABA change.
                prefix_hash.update(body)
                prefix_size += len(body)
                _write(outputs[name], body)
            if (prefix_size, prefix_hash.digest()) != (expected_size, expected_hash):
                fail('conflict', 'Copied native resource prefix differs from its private source witness')
            for padding, pixels in resource_parts[name]:
                if padding:
                    _write(outputs[name], bytes(padding))
                for offset in range(0, len(pixels), 65536):
                    self.serialized.check()
                    _write(outputs[name], pixels[offset:offset + 65536])
        self.checked(sources, index, config, context)
