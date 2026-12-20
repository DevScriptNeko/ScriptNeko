"""Native SerializedFile/resS raw textures. SPDX-License-Identifier: GPL-3.0-only

Streamed images are presented as ordinary inline Texture2D object bodies, using
Unity's documented positive image-data array (without StreamingInfo). Changed objects
are appended to the SerializedFile; original resource sidecars stay verbatim.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativeFile, NativePackageContext
from .archive import _aliases, _size, _write
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .texture import MAX_BYTES, Layout, describe, engine_version, same
from .freeze import mapping as capture_mapping, configuration as capture_configuration

VARIANT = "serialized-raw-textures-ress-inline-v1"


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class TextureRecord:
    object_key: str
    layout: Layout
    pixel_file: str
    pixel_offset: int
    prefix: bytes
    tail: bytes


@dataclass(frozen=True)
class Snapshot:
    asset_index: ArchiveIndex
    files: tuple


class SerializedTexturePackageCodec:
    api_version = 2
    codec_id = "vn_unity_container:serialized-textures"
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.serialized = SerializedArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        required = {"variant", "unity_version", "asset_file", "resource_files"}
        if (not isinstance(config, Mapping) or not required <= set(config) <= required | {"resource_aliases"}
                or config["variant"] != VARIANT or type(config["asset_file"]) is not str
                or type(config["resource_files"]) not in (list, tuple)
                or not 0 <= len(config["resource_files"]) <= 16):
            fail("config", "Pin a SerializedFile and its exact required resource sidecars")
        engine_version(config["unity_version"])
        names = [config["asset_file"], *config["resource_files"]]
        for name in names:
            NativeFile(name)
        if len(names) != len(set(names)) or len({PurePosixPath(name).name.casefold() for name in config["resource_files"]}) != len(config["resource_files"]):
            fail("config", "Resource sidecar names must be unique and unambiguous")
        aliases = config.get("resource_aliases", {})
        if (not isinstance(aliases, Mapping) or len(aliases) > 64
                or any(type(key) is not str or len(key) > 4096 or type(value) is not str
                       or value not in config["resource_files"] for key, value in aliases.items())):
            fail("config", "Native resource aliases must select only supplied sidecar names")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail("context", "Native texture packages require the host package context")

    @staticmethod
    def serialized_config(config):
        return {"variant": SERIALIZED, "unity_version": config["unity_version"]}

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        required = {config["asset_file"], *config["resource_files"]}
        if not isinstance(sources, Mapping) or set(sources) != required:
            fail("sources", "Select exactly the required SerializedFile and resource sidecars")

    def witness(self, stream):
        count = _size(stream)
        if not 0 <= count <= 16 * 1024**3:
            fail("limit", "Native resource sidecar exceeds16GiB")
        first = self.serialized.read(stream, 0, min(64, count))
        last = self.serialized.read(stream, max(0, count-64), min(64, count))
        return count, sha256(first + last).digest()

    def package_witness(self, sources, name, config, index):
        return self.witness(sources[name])

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        return describe(prefix, unity_version, size)

    @staticmethod
    def member_name(name, layout):
        return name

    def inline_tail(self, source, offset, count):
        if not 0 <= count <= 7:
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail

    def inspect(self, sources, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError("mapping", "Native package inputs cannot be captured safely") from error
        self.inputs(sources, config, context)
        asset_name = config["asset_file"]
        stream = sources[asset_name]
        index = self.serialized.inspect(stream, self.serialized_config(config))
        file_facts = tuple((name, *self.package_witness(sources, name, config, index))
                           for name in sorted(sources))
        resources = {PurePosixPath(name).name: name for name in config["resource_files"]}
        members = []
        for original in index.members:
            if original.state.class_id != 28:
                continue
            self.serialized.check()
            record = original.state
            base = index.state.data_offset + record.relative_offset
            raw = self.serialized.read(stream, base, min(record.size, 65536 + 8192))
            try:
                layout = self.describe_texture(raw, config["unity_version"], record.size)
            except GameAssetError:
                # This codec exposes a defined raw-texture subset. Other native
                # objects and unsupported formats remain opaque passthrough.
                continue
            if layout.stream_path:
                # Names select only host-supplied streams, never filesystem paths.
                path = PurePosixPath(layout.stream_path)
                aliases = config.get("resource_aliases", {})
                if layout.stream_path in aliases:
                    pixel_file = aliases[layout.stream_path]
                elif (not path.is_absolute() and ".." not in path.parts and ":" not in layout.stream_path
                        and "\\" not in layout.stream_path and path.name in resources):
                    pixel_file = resources[path.name]
                else:
                    continue
                pixel_offset = layout.stream_offset
                if pixel_offset + layout.byte_count > _size(sources[pixel_file]):
                    fail("bounds", "Texture2D streamed pixels exceed their pinned resource sidecar")
                remaining = record.size - layout.metadata_end
                if not 0 <= remaining <= 7 or any(self.serialized.read(stream, base + layout.metadata_end, remaining)):
                    continue
                prefix = bytearray(layout.prefix)
                struct.pack_into("<i", prefix, len(prefix)-4, layout.byte_count)
                prefix, tail = bytes(prefix), b""
            else:
                pixel_file, pixel_offset = asset_name, base + layout.pixel_offset
                count = record.size - layout.pixel_offset - layout.byte_count
                tail = self.inline_tail(stream, pixel_offset + layout.byte_count, count)
                if tail is None:
                    continue
                prefix = layout.prefix
            if len(prefix) + layout.byte_count + len(tail) > MAX_BYTES:
                continue
            value = TextureRecord(original.key, layout, pixel_file, pixel_offset, prefix, tail)
            members.append(ArchiveMember(original.key, self.member_name(original.name, layout), len(prefix)+layout.byte_count+len(tail), value))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(index, file_facts))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail("conflict", "Native texture package or any derived snapshot field changed")
        return fresh

    def project(self, sources, member, output):
        entry = member.state
        prefix, tail = entry.prefix, entry.tail
        stream, offset, count = sources[entry.pixel_file], entry.pixel_offset, entry.layout.byte_count
        for position in range(0, len(prefix), 65536):
            _write(output, prefix[position:position+65536])
        for raw in self.serialized.blocks(stream, offset, count):
            _write(output, raw)
        for position in range(0, len(tail), 65536):
            _write(output, tail[position:position+65536])

    def read_member(self, sources, index, member_key, output, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError("mapping", "Native package inputs cannot be captured safely") from error
        if type(member_key) is not str:
            fail("unknown_member", "Texture package keys must be strings")
        fresh = self.checked(sources, index, config, context)
        member = fresh.member(member_key)
        if any(_aliases(stream, output) for stream in sources.values()):
            fail("stream", "Native texture output must differ from all sources")
        self.project(sources, member, output)
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources, 17)
            outputs = capture_mapping(outputs, 17)
            replacements = capture_mapping(replacements)
        except ValueError as error:
            raise GameAssetError("mapping", "Native package stream mappings cannot be captured safely") from error
        fresh = self.checked(sources, index, config, context)
        if not isinstance(outputs, Mapping) or set(outputs) != set(sources) or not isinstance(replacements, Mapping):
            fail("sources", "Texture package rebuild requires the exact complete native output set")
        if any(_aliases(source, output) for source in sources.values() for output in outputs.values()):
            fail("stream", "Native package outputs must differ from all sources")
        output_values = list(outputs.values())
        if any(_aliases(a, b) for i, a in enumerate(output_values) for b in output_values[i+1:]):
            fail("stream", "Native package outputs cannot alias each other")
        for output in output_values:
            try:
                output.seek(0, 2)
                if output.tell() != 0:
                    fail("stream", "Native package outputs must be empty")
            except AttributeError:
                pass
        changes = {}
        if len(replacements) > len(fresh.members) or any(type(key) is not str for key in replacements):
            fail("unknown_member", "Unknown native texture replacement")
        for key, incoming in replacements.items():
            member = fresh.member(key)
            if any(_aliases(incoming, stream) for stream in [*sources.values(), *outputs.values()]):
                fail("stream", "Native texture replacement must be a separate stream")
            if _size(incoming) != member.size:
                fail("geometry", "Texture replacement must retain its complete native inline layout")
            raw = self.serialized.read(incoming, 0, member.size)
            repeated = self.serialized.read(incoming, 0, member.size)
            if raw != repeated or _size(incoming) != member.size:
                fail("conflict", "Native texture replacement changed during freeze")
            entry = member.state
            if not raw.startswith(entry.prefix) or not raw.endswith(entry.tail):
                fail("metadata", "Texture replacement changed native metadata/stream layout")
            expected = BytesIO()
            self.project(sources, member, expected)
            if raw != expected.getvalue():
                if entry.layout.stream_path:
                    fail("stream_write_unsupported", "Cannot safely change streamed textures until a structure-preserving writer is available")
                changes[entry.object_key] = BytesIO(raw)
        self.checked(sources, index, config, context)
        asset = config["asset_file"]
        self.serialized.rebuild(sources[asset], fresh.state.asset_index, changes, outputs[asset], self.serialized_config(config))
        for name in config["resource_files"]:
            for raw in self.serialized.blocks(sources[name], 0, _size(sources[name])):
                _write(outputs[name], raw)
        self.checked(sources, index, config, context)
