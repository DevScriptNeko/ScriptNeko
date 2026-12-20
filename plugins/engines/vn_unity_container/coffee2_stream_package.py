"""Version-pinned Unity packages that preserve native streamed textures.

SPDX-License-Identifier: GPL-3.0-only
Original source path and resource prefix are retained; modified payloads append.
No game code or assets are included. Runtime compatibility remains unverified.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from json import dumps
import struct
from .texture_package import SerializedTexturePackageCodec
from .simple_textasset import MAX_NAME, MAX_SCRIPT, decode
from .opus_actor_links import collect
from .opus_story import MAX_PROJECTION, PROJECTION
from .mixed_package import MAX_SOURCE, MAX_GROUP, fail
from .archive import _size, _aliases, _write
from .freeze import mapping as capture_mapping, configuration as capture_configuration
from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

@dataclass(frozen=True)
class TextRecord:
    asset_file: str
    offset: int
    prefix: bytes
    bom: bytes
    envelope: bytes = b''


class Coffee2StreamPackage(SerializedTexturePackageCodec):
    codec_id='vn_unity_container:coffee2-stream-preserve'
    unity_versions = ('2020.3.40f1',)
    offset_format = 'Q'
    max_source = MAX_SOURCE
    max_group = MAX_GROUP
    max_text = MAX_SCRIPT
    batch_read_api_version = 1

    def witness(self, stream):
        size = _size(stream)
        if not 0 <= size <= self.max_source:
            fail('limit', 'Native source exceeds its byte budget')
        digest = sha256()
        for block in self.serialized.blocks(stream, 0, size):
            digest.update(block)
        if _size(stream) != size:
            fail('conflict', 'Native source size changed during snapshot capture')
        return size, digest.digest()

    def inspect(self, sources, config, *, context):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unstable configuration') from error
        if config.get('unity_version') not in self.unity_versions:
            fail('config', 'Requires the qualified Unity version')
        return super().inspect(sources, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Native stream inputs cannot be captured') from error
        fresh = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(fresh.members)
                or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)
                or not callable(open_output)):
            fail('contract', 'Native stream batch requires bounded unique keys and an output factory')
        members = tuple(fresh.member(key) for key in keys)
        for member in members:
            with open_output(member.key) as output:
                if any(_aliases(source, output) for source in sources.values()):
                    fail('stream', 'Native stream output must differ from all sources')
                self.project(sources, member, output)
        self.checked(sources, index, config, context)

    def project(self, sources, member, output):
        entry = member.state
        if type(entry) is TextRecord:
            if entry.envelope:
                for offset in range(0, len(entry.envelope), 65536):
                    _write(output, entry.envelope[offset:offset + 65536])
            for block in self.serialized.blocks(sources[entry.asset_file], entry.offset, member.size - len(entry.envelope)):
                _write(output, block)
        else:
            super().project(sources, member, output)

    def decode_selected_text(self, raw):
        return decode(raw, max_script=self.max_text)

    def max_text_replacement_size(self, entry):
        return self.max_text + MAX_NAME + 8

    def validate_text_replacement(self, entry, original, raw):
        try:
            text = self.decode_selected_text(raw)
        except FormatError as error:
            raise GameAssetError('metadata', 'Invalid native TextAsset replacement') from error
        if (text.prefix, text.bom) != (entry.prefix, entry.bom):
            fail('metadata', 'Native TextAsset name or encoding changed')

    def resource_output_limit(self, index, resource):
        return self.max_source

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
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
            entry = member.state
            if type(entry) is TextRecord:
                size = _size(incoming)
                if not 8 <= size - len(entry.envelope) <= self.max_text_replacement_size(entry):
                    fail('limit', 'Native TextAsset exceeds its byte budget')
                raw = self.serialized.read(incoming, 0, size)
                if self.serialized.read(incoming, 0, size) != raw or _size(incoming) != size:
                    fail('conflict', 'Native TextAsset changed during capture')
                if not raw.startswith(entry.envelope):
                    fail('metadata', 'Derived TextAsset metadata changed')
                raw = raw[len(entry.envelope):]
                original = self.serialized.read(sources[entry.asset_file], entry.offset, member.size - len(entry.envelope))
                self.validate_text_replacement(entry, original, raw)
                if original != raw:
                    object_changes[key] = BytesIO(raw)
                captured_amount += size
                if captured_amount > 256 * 1024**2:
                    fail('limit', 'Native replacement batch exceeds 256 MiB')
                continue
            if _size(incoming) != member.size:
                fail('geometry', 'Mixed normalized replacement retains its complete exact geometry')
            captured_amount += member.size
            if captured_amount > 256 * 1024**2:
                fail('limit', 'Mixed native replacement batch exceeds 256 MiB')
            raw = self.serialized.read(incoming, 0, member.size)
            repeated = self.serialized.read(incoming, 0, member.size)
            if raw != repeated or _size(incoming) != member.size:
                fail('conflict', 'Mixed normalized replacement changed during capture')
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
            # Only its known resource offset changes. The normalized
            # inline wrapper is never copied into a streamed game object.
            resource = entry.pixel_file
            if resource not in resource_parts:
                fail('sources', 'Streamed texture must select a declared resource sidecar')
            count, cursor = entry.layout.byte_count, resource_sizes[resource]
            padding = (-cursor) % 4
            offset = cursor + padding
            if offset > 0xFFFFFFFF or offset + count > self.resource_output_limit(fresh, resource):
                fail('limit', 'Appended texture payload exceeds its uint32 or source byte bound')
            pixels = raw[len(entry.prefix):len(raw) - len(entry.tail) if entry.tail else len(raw)]
            if len(pixels) != count:
                fail('geometry', 'Normalized mip payload differs from the native stream size')
            original = fresh.state.asset_index.member(entry.object_key)
            native = bytearray(self.serialized.read(sources[asset], fresh.state.asset_index.state.data_offset
                + original.state.relative_offset, original.size))
            if native[:entry.layout.pixel_offset] != entry.layout.prefix:
                fail('conflict', 'Streamed native descriptor prefix changed')
            if struct.unpack_from(f'<{self.offset_format}I', native, entry.layout.pixel_offset) != (entry.layout.stream_offset, count):
                fail('metadata', 'Streamed native descriptor no longer has the expected resource range')
            struct.pack_into(f'<{self.offset_format}', native, entry.layout.pixel_offset, offset)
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
        if asset_output_size > self.max_source or asset_output_size + sum(resource_sizes.values()) > self.max_group:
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



class Unity2019StreamPackage(Coffee2StreamPackage):
    codec_id = 'vn_unity_container:unity2019-stream-preserve'
    unity_versions = ('2019.3.6f1',)
    offset_format = 'I'


class Unity2018StreamPackage(Unity2019StreamPackage):
    codec_id = 'vn_unity_container:unity2018-stream-preserve'
    unity_versions = ('2018.4.9f1',)


class SelectedTextTexturePackage(Coffee2StreamPackage):
    max_source = 0xFFFFFFFF
    max_group = 6 * 1024**3


    @classmethod
    def validate_config(cls, config):
        base = dict(config)
        text_members = base.pop('text_members', None)
        if (base.get('unity_version') not in cls.unity_versions or type(text_members) not in (tuple, list)
                or len(text_members) > 512
                or any(type(name) is not str or not name.startswith('class-49/')
                       or not name.endswith('.textasset') for name in text_members)
                or len(set(text_members)) != len(text_members)):
            fail('config', 'Select exact TextAssets and a qualified Unity player')
        SerializedTexturePackageCodec.validate_config(base)

    def inspect(self, sources, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Mixed native inputs cannot be captured') from error
        index = SerializedTexturePackageCodec.inspect(self, sources, config, context=context)
        if sum(size for _, size, _ in index.state.files) > self.max_group:
            fail('limit', 'Mixed physical source group exceeds its byte budget')
        asset_file = config['asset_file']
        selected = frozenset(config['text_members'])
        texts = []
        for member in index.state.asset_index.members:
            if member.name not in selected:
                continue
            if member.state.class_id != 49 or not 8 <= member.size <= self.max_text + MAX_NAME + 8:
                fail('variant', 'Selected TextAsset differs from its pinned native layout')
            offset = index.state.asset_index.state.data_offset + member.state.relative_offset
            try:
                text = self.decode_selected_text(self.serialized.read(sources[asset_file], offset, member.size))
            except FormatError as error:
                raise GameAssetError('variant', 'Selected TextAsset is unsupported') from error
            texts.append(ArchiveMember(member.key, member.name, member.size,
                                      TextRecord(asset_file, offset, text.prefix, text.bom)))
        if len(texts) != len(selected):
            fail('sources', 'A selected TextAsset is missing')
        return ArchiveIndex(self.codec_id, index.members + tuple(texts), index.state)


class WeeNativePackage(SelectedTextTexturePackage):
    codec_id = 'vn_unity_container:wee-texture-textasset'
    unity_versions = ('2018.4.36f1', '2018.4.0f1')
    offset_format = 'I'


class OpusNativePackage(SelectedTextTexturePackage):
    codec_id = 'vn_unity_container:opus-texture-textasset'
    unity_versions = ('2020.3.35f1',)
    max_text = 4 * MAX_SCRIPT


    def inspect(self, sources, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'OPUS native inputs cannot be captured') from error
        index = super().inspect(sources, config, context=context)
        return self.attach_speakers(sources, index)

    def attach_speakers(self, sources, index, scenes=()):
        text = tuple(member for member in index.members if type(member.state) is TextRecord)
        if not text:
            return index
        if len(text) != 1 or text[0].name != 'class-49/path-p917.textasset':
            fail('config', 'Select the pinned OPUS StoryLocalization object')
        member = text[0]
        raw = dumps(collect(self.serialized, sources[member.state.asset_file], index.state.asset_index, scenes),
                    ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('ascii')
        if not 2 <= len(raw) <= MAX_PROJECTION:
            fail('limit', 'OPUS speaker metadata exceeds its byte budget')
        envelope = PROJECTION + len(raw).to_bytes(4, 'little') + raw
        projected = ArchiveMember(member.key, member.name, member.size - len(member.state.envelope) + len(envelope),
                                  replace(member.state, envelope=envelope))
        members = tuple(projected if item is member else item for item in index.members)
        return ArchiveIndex(self.codec_id, members, index.state)


class TinaTexturePackage(Coffee2StreamPackage):
    codec_id = 'vn_unity_container:tina-texture-stream-preserve'
    unity_versions = ('2017.4.25f1',)
    offset_format = 'I'
