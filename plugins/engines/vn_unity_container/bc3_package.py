# SPDX-License-Identifier: GPL-3.0-only
"""Separate bounded DXT5 SerializedFile/resS route; raw route is unchanged."""
from hashlib import sha256
from pathlib import PurePosixPath
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .texture_package import SerializedTexturePackageCodec, TextureRecord, Snapshot, VARIANT as RAW
from .texture_bc3 import describe, UNITY, MAX_BYTES
from .freeze import mapping as capture_mapping, configuration as capture_configuration
from .archive import _size

VARIANT = 'serialized-dxt5-textures-ress-inline-palette-v1'
MAX_NATIVE_SOURCE = 64 * 1024**2


class Bc3SerializedPackageCodec(SerializedTexturePackageCodec):
    codec_id = 'vn_unity_container:serialized-bc3-textures'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            safe = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unity BC3 package configuration cannot be captured') from error
        if safe.get('variant') != VARIANT or safe.get('unity_version') != UNITY:
            raise GameAssetError('config', 'Select the explicit2017.4.36f1 DXT5 native package')
        original = dict(safe, variant=RAW)
        SerializedTexturePackageCodec.validate_config(original)

    def witness(self, stream):
        size = _size(stream)
        if not 0 <= size <= MAX_NATIVE_SOURCE:
            raise GameAssetError('limit', 'Initial Unity BC3 native package sources are bounded to64MiB each')
        result = sha256()
        for block in self.serialized.blocks(stream, 0, size):
            result.update(block)
        return size, result.digest()

    def inspect(self, sources, config, *, context):
        try:
            config, sources = capture_configuration(config), capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unity BC3 package inputs cannot be captured') from error
        self.inputs(sources, config, context)
        asset_name, stream = config['asset_file'], sources[config['asset_file']]
        if sum(_size(source) for source in sources.values()) > MAX_NATIVE_SOURCE:
            raise GameAssetError('limit', 'Initial Unity BC3 complete native package exceeds64MiB')
        index = self.serialized.inspect(stream, self.serialized_config(config))
        file_facts = tuple((name, *self.witness(sources[name])) for name in sorted(sources))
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
                if error.code not in {'variant', 'bounds', 'metadata', 'limit', 'truncated'}:
                    raise
                continue
            if layout.stream_path:
                path = PurePosixPath(layout.stream_path)
                aliases = config.get('resource_aliases', {})
                if layout.stream_path in aliases:
                    pixel_file = aliases[layout.stream_path]
                elif (not path.is_absolute() and '..' not in path.parts and ':' not in layout.stream_path
                        and '\\' not in layout.stream_path and path.name in resources):
                    pixel_file = resources[path.name]
                else:
                    continue
                pixel_offset = layout.stream_offset
                if pixel_offset + layout.byte_count > _size(sources[pixel_file]):
                    raise GameAssetError('bounds', 'Unity BC3 streamed mip bytes exceed the exact sidecar')
                remaining = record.size - layout.metadata_end
                if not 0 <= remaining <= 7 or any(self.serialized.read(stream, base + layout.metadata_end, remaining)):
                    continue
                projected_prefix = bytearray(layout.prefix)
                struct.pack_into('<i', projected_prefix, len(projected_prefix) - 4, layout.byte_count)
                projected_prefix, tail = bytes(projected_prefix), b''
            else:
                pixel_file, pixel_offset = asset_name, base + layout.pixel_offset
                remaining = record.size - layout.pixel_offset - layout.byte_count
                if not 0 <= remaining <= 7:
                    continue
                tail = self.serialized.read(stream, pixel_offset + layout.byte_count, remaining)
                if any(tail):
                    continue
                projected_prefix = layout.prefix
            if len(projected_prefix) + layout.byte_count + len(tail) > MAX_BYTES:
                continue
            state = TextureRecord(original.key, layout, pixel_file, pixel_offset, projected_prefix, tail)
            members.append(ArchiveMember(original.key, original.name,
                len(projected_prefix) + layout.byte_count + len(tail), state))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(index, file_facts))
