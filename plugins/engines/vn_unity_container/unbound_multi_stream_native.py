"""Private streamed texture preservation experiment; GPL-3.0-only.
Rebuild adapted from this project's mixed_package.py; no game assets included.
"""
from io import BytesIO
from contextlib import ExitStack
import tempfile
from hashlib import sha256
import struct
from pathlib import PurePosixPath
from .texture import describe
from .texture_package import SerializedTexturePackageCodec
from .mixed_package import MAX_SOURCE, MAX_GROUP, fail, MixedSerializedTexturePackageCodec
from .archive import _size, _aliases, _write
from .freeze import mapping as capture_mapping, configuration as capture_configuration
from scriptneko.sdk import GameAssetError

class UnboundMultiStreamNative(SerializedTexturePackageCodec):
    codec_id='vn_unity_container:unbound-multi-stream-native'
    witness=MixedSerializedTexturePackageCodec.witness
    max_native_source=MAX_SOURCE
    max_native_group=MAX_GROUP
    def inspect(self,sources,config,*,context):
        try: config=capture_configuration(config)
        except ValueError as error: raise GameAssetError('config','Unstable configuration') from error
        if config.get('unity_version')!='2020.3.31f1': fail('config','Requires qualified Unity 2020 version')
        try:
            streams = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unstable source mapping') from error
        index = super().inspect(streams,config,context=context)
        ranges = {}
        asset = config['asset_file']
        aliases = config.get('resource_aliases', {})
        resources = {PurePosixPath(name).name: name for name in config['resource_files']}
        source = streams[asset]
        seen_placeholders = set()
        for member in index.state.asset_index.members:
            if member.state.class_id != 28:
                continue
            start = index.state.asset_index.state.data_offset + member.state.relative_offset
            raw = self.serialized.read(source, start, min(member.size, 65536 + 8192))
            try:
                layout = describe(raw, config['unity_version'], member.size)
            except GameAssetError as error:
                # This exact, independently checked object is a zero-dimensional,
                # zero-byte, non-streamed placeholder in the qualified build.
                if (PurePosixPath(asset).name, member.state.path_id) not in {('resources.assets',219),('sharedassets0.assets',660)} or member.size != 120:
                    raise GameAssetError('variant', 'Unclassified texture may reference a resource stream') from error
                complete = self.serialized.read(source, start, member.size)
                if sha256(complete).hexdigest() != 'cee4ee01807188f1a091c4c732e747d0c4dbebf026fd5f5a2013483a431eb7cb':
                    raise GameAssetError('variant', 'Unclassified texture may reference a resource stream') from error
                seen_placeholders.add(member.state.path_id)
                continue
            if not layout.stream_path:
                continue
            path = PurePosixPath(layout.stream_path)
            if layout.stream_path in aliases:
                resource = aliases[layout.stream_path]
            elif (not path.is_absolute() and '..' not in path.parts and ':' not in layout.stream_path
                  and '\\' not in layout.stream_path and path.name in resources):
                resource = resources[path.name]
            else:
                fail('sources', 'A texture references an unresolved resource stream')
            stop = layout.stream_offset + layout.byte_count
            if stop > _size(streams[resource]):
                fail('bounds', 'A texture stream exceeds its resource')
            ranges.setdefault(resource, []).append((layout.stream_offset, stop))
        expected = {'resources.assets': {219}, 'sharedassets0.assets': {660}}.get(PurePosixPath(asset).name, set())
        if seen_placeholders != expected:
            fail('variant', 'The qualified placeholder set changed')
        for intervals in ranges.values():
            end = 0
            for start, stop in sorted(intervals):
                if start < end:
                    fail('overlap', 'Streamed texture ranges overlap')
                end = max(end, stop)
        if (set(sources) != set(streams) or any(sources[name] is not stream for name, stream in streams.items())
                or any(self.witness(streams[name]) != (size, digest) for name, size, digest in index.state.files)):
            fail('conflict', 'Native sources changed during complete range validation')
        return index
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
            if offset > 0xFFFFFFFF or offset + count > self.max_native_source:
                fail('limit', 'Appended texture payload exceeds its uint32 or source byte bound')
            pixels = raw[len(entry.prefix):len(raw) - len(entry.tail) if entry.tail else len(raw)]
            if len(pixels) != count:
                fail('geometry', 'Normalized mip payload differs from the native stream size')
            original = fresh.state.asset_index.member(entry.object_key)
            native = bytearray(self.serialized.read(sources[asset], fresh.state.asset_index.state.data_offset
                + original.state.relative_offset, original.size))
            if native[:entry.layout.pixel_offset] != entry.layout.prefix:
                fail('conflict', 'Streamed native descriptor prefix changed')
            if struct.unpack_from('<QI', native, entry.layout.pixel_offset) != (entry.layout.stream_offset, count):
                fail('metadata', 'Streamed native descriptor no longer has the expected uint32 range')
            struct.pack_into('<Q', native, entry.layout.pixel_offset, offset)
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
        if (asset_output_size > self.max_native_source
                or asset_output_size + sum(resource_sizes.values()) > self.max_native_group):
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
