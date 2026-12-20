# SPDX-License-Identifier: GPL-3.0-only
"""Private candidate for one exact Mermaid SerializedFile/StreamingInfo group."""
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext
from . import native_crunch
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .mermaid_archives import MermaidTextureWriter, UNITY
from .mermaid_crunch_meta import CrunchRecord, describe, replace_stream
from .snapshot import same
from .texture_package import VARIANT as RAW_PACKAGE

VARIANT = "mermaid-outer-unity6-mixed-textures-v1"
BASE = "PARANORMASIGHT_2_Data/"
ASSETS = tuple(BASE + name for name in ("globalgamemanagers.assets", "resources.assets",
                                         "sharedassets0.assets", "sharedassets1.assets"))
RAW_FAMILIES = {1: "raw", 4: "raw", 12: "bc3"}
MAX_CRUNCH = 128 * 1024**2
MAX_DESCRIPTOR = 4096


def fail(code, message):
    raise GameAssetError(code, message)


class OuterRawWriter(MermaidTextureWriter):
    max_source = 384 * 1024**2

    def inline_tail(self, source, offset, count):
        if count == 16:
            tail = self.serialized.read(source, offset, count)
            return tail if tail == bytes(16) else None
        return super().inline_tail(source, offset, count)

    def project_without_extension(self, sources, member, output):
        entry = member.state
        _write(output, entry.prefix)
        stream = sources[entry.pixel_file]
        for raw in self.serialized.blocks(stream, entry.pixel_offset, entry.layout.byte_count):
            _write(output, raw)


@dataclass(frozen=True)
class RawView:
    stripped_tail: bytes


@dataclass(frozen=True)
class CrunchView:
    descriptor: bytes
    layout: CrunchRecord
    identity: native_crunch.CrunchInfo
    digest: bytes


class MermaidOuterTexturePackage:
    api_version = 2
    version = "1.0.0"
    codec_id = "vn_unity_container:mermaid-outer-unity6-textures"
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None, scratch_dir=None):
        self.raw = OuterRawWriter(cancellation)
        self.serial = self.raw.serialized
        self.scratch_dir = scratch_dir

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "asset_file"}
                or config["variant"] != VARIANT or type(config["asset_file"]) is not str
                or config["asset_file"] not in ASSETS):
            fail("config", "Select one exact Mermaid player asset carrier")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail("context", "Mermaid texture packages require the host package context")

    def inputs(self, sources, config, context):
        try:
            config = configuration(config)
            sources = mapping(sources, 2)
        except ValueError as error:
            raise GameAssetError("mapping", "Mermaid asset pair inputs cannot be captured") from error
        self.validate_context(config, context=context)
        asset = config["asset_file"]
        names = asset, asset + ".resS"
        if set(sources) != set(names) or _aliases(*(sources[name] for name in names)):
            fail("sources", "Select both independent physical Mermaid texture sources")
        raw_config = {"variant": RAW_PACKAGE, "unity_version": UNITY,
                      "asset_file": asset, "resource_files": (names[1],)}
        return sources, names, raw_config

    def inspect(self, sources, config, *, context):
        sources, names, raw_config = self.inputs(sources, config, context)
        return self._inspect(sources, names, raw_config, context)

    def _inspect(self, sources, names, raw_config, context):
        asset, sidecar = names
        raw_index = self.raw.inspect(sources, raw_config, context=context)
        native = raw_index.state.asset_index
        rows = {}
        for member in raw_index.members:
            fmt = member.state.layout.native_format
            if fmt not in RAW_FAMILIES:
                continue
            stripped = member.state.tail if fmt in (1, 4) and member.state.tail == bytes(16) else b""
            name = member.name.removesuffix(".texture2d") + "." + RAW_FAMILIES[fmt] + ".texture2d"
            rows[member.key] = ArchiveMember(member.key, name, member.size - len(stripped), RawView(stripped))
        resource_size = _size(sources[sidecar])
        for member in native.members:
            if member.state.class_id != 28 or member.key in rows:
                continue
            address = native.state.data_offset + member.state.relative_offset
            prefix = self.serial.read(sources[asset], address, min(member.size, MAX_DESCRIPTOR))
            record = describe(prefix)
            if record is None:
                continue
            if (len(prefix) != member.size or record.resource != PurePosixPath(sidecar).name
                    or record.pixel_offset + record.pixel_size > resource_size or record.pixel_size > MAX_CRUNCH):
                fail("bounds", "Mermaid Crunch descriptor does not point into its exact linked sidecar")
            payload = self.serial.read(sources[sidecar], record.pixel_offset, record.pixel_size)
            info = native_crunch.inspect(payload)
            if (info.width, info.height, info.levels, info.native_format) != (record.width, record.height, record.mips, 29):
                fail("geometry", "Mermaid Crunch object and payload identities disagree")
            view = CrunchView(prefix, record, info, sha256(payload).digest())
            name = member.name.removesuffix(".texture2d") + ".crunch.texture2d"
            rows[member.key] = ArchiveMember(member.key, name, len(payload), view)
        return ArchiveIndex(self.codec_id, tuple(rows[key] for key in sorted(rows)), raw_index)

    def checked(self, sources, names, raw_config, index, context):
        fresh = self._inspect(sources, names, raw_config, context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail("conflict", "Mermaid outer image projection changed")
        return fresh

    def _project(self, sources, names, index, member, output):
        if _size(output) or any(_aliases(output, source) for source in sources.values()):
            fail("stream", "Mermaid image projection requires a new independent output")
        entry = member.state
        if type(entry) is RawView:
            base_member = index.state.member(member.key)
            if entry.stripped_tail:
                self.raw.project_without_extension(sources, base_member, output)
            else:
                self.raw.project(sources, base_member, output)
            return
        payload = self.serial.read(sources[names[1]], entry.layout.pixel_offset, member.size)
        if sha256(payload).digest() != entry.digest:
            fail("conflict", "Streamed Mermaid Crunch payload changed during projection")
        _write(output, payload)

    def read_member(self, sources, index, member_key, output, config, *, context):
        sources, names, raw_config = self.inputs(sources, config, context)
        if type(member_key) is not str:
            fail("member", "Mermaid image keys must be strings")
        fresh = self.checked(sources, names, raw_config, index, context)
        self._project(sources, names, fresh, fresh.member(member_key), output)
        self.checked(sources, names, raw_config, index, context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        sources, names, raw_config = self.inputs(sources, config, context)
        fresh = self.checked(sources, names, raw_config, index, context)
        if (type(keys) is not tuple or len(keys) > len(fresh.members) or not callable(open_output)
                or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)):
            fail("member", "Mermaid image batches require bounded unique keys")
        for member in tuple(fresh.member(key) for key in keys):
            with open_output(member.key) as output:
                self._project(sources, names, fresh, member, output)
        self.checked(sources, names, raw_config, index, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        sources, names, raw_config = self.inputs(sources, config, context)
        try:
            outputs, replacements = mapping(outputs, 2), mapping(replacements, len(index.members))
        except (AttributeError, ValueError) as error:
            raise GameAssetError("mapping", "Mermaid outer output mappings cannot be captured") from error
        if (set(outputs) != set(names) or _aliases(*(outputs[name] for name in names))
                or any(_size(out) or any(_aliases(out, source) for source in sources.values())
                       for out in outputs.values())):
            fail("stream", "Mermaid output requires both new independent streams")
        fresh = self.checked(sources, names, raw_config, index, context)
        raw_edits, crunch_edits, total = {}, {}, 0
        for key, incoming in replacements.items():
            member = fresh.member(key)
            entry = member.state
            if any(_aliases(incoming, stream) for stream in (*sources.values(), *outputs.values())):
                fail("stream", "Mermaid replacement cannot alias a physical input or output")
            size = _size(incoming)
            total += size
            if total > self.raw.max_source:
                fail("limit", "Mermaid texture replacement batch exceeds the native bound")
            if type(entry) is RawView and size != member.size:
                fail("geometry", "Mermaid raw replacements retain complete geometry")
            if type(entry) is CrunchView and not 64 <= size <= MAX_CRUNCH:
                fail("limit", "Mermaid Crunch replacement exceeds its bound")
            payload = self.serial.read(incoming, 0, size)
            if _size(incoming) != size or self.serial.read(incoming, 0, size) != payload:
                fail("conflict", "Mermaid replacement changed during capture")
            if type(entry) is RawView:
                raw_edits[key] = BytesIO(payload + entry.stripped_tail)
            elif sha256(payload).digest() != entry.digest:
                geometry, _ = native_crunch.unpack(payload)
                if geometry != entry.identity:
                    fail("geometry", "Mermaid Crunch replacement changed native geometry or metadata")
                crunch_edits[key] = payload
        if not crunch_edits:
            self.raw.rebuild(sources, fresh.state, raw_edits, outputs, raw_config, context=context)
            return
        with ExitStack() as temporary:
            carried = sources
            if raw_edits:
                carried = {name: temporary.enter_context(TemporaryFile(dir=self.scratch_dir))
                           for name in names}
                self.raw.rebuild(sources, fresh.state, raw_edits, carried, raw_config, context=context)
                for stream in carried.values():
                    stream.flush()
            self._append_crunch(carried, names, raw_config, fresh, crunch_edits, outputs)
        self.checked(sources, names, raw_config, index, context)

    def _append_crunch(self, sources, names, raw_config, index, edits, outputs):
        asset, sidecar = names
        asset_file, sidecar_file = sources[asset], sources[sidecar]
        config = self.raw.serialized_config(raw_config)
        native = self.serial.inspect(asset_file, config)
        resource_size, asset_size = _size(sidecar_file), _size(asset_file)
        offset, cursor = resource_size, asset_size - native.state.data_offset
        replacements, parts = {}, []
        for key, payload in sorted(edits.items()):
            original = index.member(key).state
            member = native.member(key)
            address = native.state.data_offset + member.state.relative_offset
            if self.serial.read(asset_file, address, member.size) != original.descriptor:
                fail("conflict", "Mermaid Crunch descriptor changed during combined export")
            count = original.layout.pixel_size
            current = self.serial.read(sidecar_file, original.layout.pixel_offset, count)
            if sha256(current).digest() != original.digest:
                fail("conflict", "Mermaid Crunch payload changed during combined export")
            padding = -offset % 16
            offset += padding
            patched = replace_stream(original.descriptor, original.layout, offset, len(payload))
            replacements[key] = BytesIO(patched)
            cursor += -cursor % 8 + len(patched)
            parts.append((padding, payload))
            offset += len(payload)
        final_asset = native.state.data_offset + cursor
        if (max(offset, final_asset) > self.raw.max_source
                or offset + final_asset > self.raw.max_group):
            fail("limit", "Combined Mermaid native output exceeds the physical bounds")
        size, expected = self.raw.witness(sidecar_file)
        if size != resource_size:
            fail("conflict", "Mermaid resource changed size before serialization")
        self.serial.rebuild(asset_file, native, replacements, outputs[asset], config)
        digest = sha256()
        for raw in self.serial.blocks(sidecar_file, 0, resource_size):
            digest.update(raw)
            _write(outputs[sidecar], raw)
        if digest.digest() != expected:
            fail("conflict", "Copied Mermaid sidecar differs from its source witness")
        for padding, payload in parts:
            _write(outputs[sidecar], bytes(padding))
            for start in range(0, len(payload), 65536):
                self.serial.check()
                _write(outputs[sidecar], payload[start:start + 65536])
