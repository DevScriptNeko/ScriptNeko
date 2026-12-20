"""Original UnityFS raw Texture2D objects. SPDX-License-Identifier: GPL-3.0-only

Nested SerializedFile/resS are read through bounded virtual streams. Only raw
Texture2D native inline projections are exposed. Other nodes/objects stay opaque.
"""
from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
import struct
import sys
import tempfile
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext
from .archive import _aliases, _size, _write, MAX_MEMBER
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT as BUNDLE
from .texture_package import SerializedTexturePackageCodec, VARIANT as PACKAGE
from .snapshot import same
from .freeze import mapping as capture_mapping, configuration as capture_configuration
from .proof_facts import ProofCache, capture as capture_proof, capture_draft, schemas, Oversize, MAX_SOURCE, SCHEMA_ID

VARIANT = "unityfs-native-raw-texture-objects-v1"
CONTEXT = NativePackageContext("und", "und")


def fail(code, message):
    raise GameAssetError(code, message)


class RangeReader:
    """Operation-local bytes-only decompression cache bounded by the archive variant."""
    def __init__(self, source, codec, index):
        self.source, self.codec, self.state = source, codec, index.state
        self.starts = tuple(block.virtual for block in self.state.blocks)
        self.cache, self.retained = OrderedDict(), 0

    def read(self, offset, count):
        if type(count) is not int or not 0 <= count <= 65536 or offset < 0 or offset + count > self.state.expanded:
            fail("bounds", "Unity virtual read exceeds its verified range/budget")
        return b''.join(self.iter_range(offset, count))

    def iter_range(self, offset, count):
        """Project one range as bounded chunks, checking packed bytes once per block.

        No block identity escapes this call without its compressed bytes. A new
        projection always rereads the source, even on a cache hit.
        """
        if (type(offset) is not int or type(count) is not int or offset < 0
                or count < 0 or offset + count > self.state.expanded):
            fail("bounds", "Unity virtual read exceeds its verified range/budget")
        remaining = count
        position = max(0, bisect_right(self.starts, offset)-1)
        for ordinal in range(position, len(self.state.blocks)):
            block = self.state.blocks[ordinal]
            if not remaining:
                break
            begin = max(offset, block.virtual)
            end = min(offset+count, block.virtual+block.expanded)
            if begin >= end:
                continue
            method = block.flags & 0x3f
            if method == 0:
                for start in range(begin, end, 65536):
                    chunk = self.codec._read(self.source, block.physical+start-block.virtual, min(65536, end-start))
                    remaining -= len(chunk)
                    yield chunk
                continue
            packed = self.codec._read(self.source, block.physical, block.stored)
            # Equal compressed bytes with the same method and output size
            # decode identically, even in different physical blocks.
            key = (block.expanded, method, packed)
            cached = self.cache.get(key)
            if cached is not None:
                decoded, weight = cached
                self.cache.move_to_end(key)
            else:
                decoded = self.codec._decode(packed, block.expanded, method, self.codec._block_limit(method))
                weight = sys.getsizeof(key) + sum(sys.getsizeof(value) for value in key) + sys.getsizeof(decoded)
                limit = self.codec.range_cache_limit
                while self.cache and (len(self.cache) >= 1024 or self.retained + weight > limit):
                    _old, (_data, old_weight) = self.cache.popitem(last=False)
                    self.retained -= old_weight
                if weight <= limit:
                    self.cache[key] = (decoded, weight)
                    self.retained += weight
            for start in range(begin, end, 65536):
                chunk = decoded[start-block.virtual:min(start+65536, end)-block.virtual]
                remaining -= len(chunk)
                yield chunk
        if remaining:
            fail("bounds", "Unity virtual storage did not cover its declared read")


class NodeStream:
    def __init__(self, reader, node):
        self.reader, self.node, self.position = reader, node, 0
    def tell(self):
        return self.position
    def seek(self, value, whence=0):
        if type(value) is not int or whence not in (0, 1, 2):
            fail("stream", "Invalid native Unity node seek")
        result = value + (self.position if whence == 1 else self.node.size if whence == 2 else 0)
        if result < 0:
            fail("stream", "Negative native Unity node seek")
        self.position = result
        return result
    def read(self, count=-1):
        if type(count) is not int or not 0 <= count <= 65536:
            fail("stream", "Native Unity node reads must remain bounded")
        count = min(count, max(0, self.node.size-self.position))
        result = self.reader.read(self.node.offset+self.position, count)
        self.position += count
        return result


@dataclass(frozen=True)
class Group:
    asset_key: str
    unity_version: str
    resources: tuple
    aliases: tuple
    texture_index: ArchiveIndex


@dataclass(frozen=True)
class TextureEntry:
    group: int
    member_key: str


@dataclass(frozen=True)
class Snapshot:
    bundle_index: ArchiveIndex
    groups: tuple


class UnityTextureBundleCodec:
    api_version = 1
    codec_id = "vn_unity_container:bundle-raw-textures"
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.bundle = PlainUnityFSArchiveCodec(cancellation)
        self.package = SerializedTexturePackageCodec(cancellation)
        self._proof_cache = ProofCache()
        self._proof_schema = schemas(sys.modules[__name__])
        self._cold_inspections = 0

    @staticmethod
    def _context():
        # The public frozen dataclass can still be forcibly mutated. Reconstruct
        # canonical context before any source, cancellation or output callback.
        if type(CONTEXT) is not NativePackageContext:
            fail("context", "Unity bundle context must be canonical")
        try:
            source = object.__getattribute__(CONTEXT, "source_locale")
            target = object.__getattribute__(CONTEXT, "target_locale")
        except AttributeError as error:
            raise GameAssetError("context", "Unity bundle context lacks a canonical language field") from error
        return NativePackageContext(source, target)

    def _digest(self, source):
        # Reuse the unchanged bounded outer parser before any full-source hash.
        # It rejects signatures/versions/flags/size/metadata/block-directory
        # faults without touching nested serialized groups or full payloads.
        gate = self.bundle.inspect(source, {"variant": BUNDLE})
        count = gate.state.size
        if count > MAX_SOURCE:
            raise Oversize()
        value = sha256()
        for position in range(0, count, 65536):
            value.update(self.bundle._read(source, position, min(65536, count-position)))
        if _size(source) != count:
            fail("conflict", "Unity physical source changed during proof hashing")
        return count, value.digest()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select the explicit UnityFS raw Texture2D object projection")

    @staticmethod
    def group_config(group, index):
        asset = index.member(group.asset_key)
        return {"variant": PACKAGE, "unity_version": group.unity_version,
                "asset_file": asset.name, "resource_files": list(group.resources), "resource_aliases": dict(group.aliases)}

    @staticmethod
    def streams(reader, index):
        return {member.name: NodeStream(reader, member.state) for member in index.members}

    @staticmethod
    def source_resources(member, resources):
        return resources

    @staticmethod
    def source_aliases(member, resources, index):
        aliases = []
        for resource in resources:
            aliases.extend([(f"archive:/{member.name}/{resource}", resource), (f"archive:/{resource}", resource)])
        return tuple(aliases)

    def inspect(self, source, config):
        context = self._context()
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "Unity bundle configuration cannot be captured safely") from error
        self.validate_config(config)
        index = self.bundle.inspect(source, {"variant": BUNDLE})
        reader = RangeReader(source, self.bundle, index)
        nodes = self.streams(reader, index)
        resources = tuple(member.name for member in index.members if member.name.lower().endswith((".ress", ".resource")))
        members, groups = [], []
        for member in index.members:
            if member.size < 20 or member.state.flags != 4:
                continue
            stream = nodes[member.name]
            stream.seek(0)
            prefix = stream.read(min(64, member.size))
            if len(prefix) < 20:
                continue
            version = struct.unpack_from(">I", prefix, 8)[0]
            if version not in (17, 21, 22):
                continue
            start = 48 if version == 22 else 20
            stream.seek(start)
            try:
                unity = stream.read(min(64, max(0, member.size-start))).split(b"\0", 1)[0].decode("ascii", "strict")
            except UnicodeError:
                continue
            selected_resources = self.source_resources(member, resources)
            aliases = self.source_aliases(member, selected_resources, index)
            params = {"variant": PACKAGE, "unity_version": unity, "asset_file": member.name,
                      "resource_files": list(selected_resources), "resource_aliases": dict(aliases)}
            supplied = {name: nodes[name] for name in [member.name, *selected_resources]}
            try:
                texture_index = self.package.inspect(supplied, params, context=context)
            except GameAssetError as error:
                if error.code in {"variant", "config"}:
                    continue
                raise
            group = Group(member.key, unity, selected_resources, tuple(aliases), texture_index)
            group_number = len(groups)
            groups.append(group)
            for texture in texture_index.members:
                # An individual changed inline object must fit the existing
                # explicit native node budget. Larger changes remain refused.
                if texture.size > MAX_MEMBER-member.size:
                    continue
                members.append(ArchiveMember(member.key+"-"+texture.key, member.key+"/"+texture.name,
                                             texture.size, TextureEntry(group_number, texture.key)))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(index, tuple(groups)))

    def _checked_uncached(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail("conflict", "Unity nested texture package or any public/opaque snapshot field changed")
        return fresh

    def checked(self, source, index, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "Unity bundle configuration cannot be captured safely") from error
        self.validate_config(config)
        context = self._context()
        try:
            draft, private = capture_draft(index, self._proof_schema)
            size, digest = self._digest(source)
            witness = draft.finish(self.bundle._check)
        except Oversize:
            return self._checked_uncached(source, index, config)
        key = (SCHEMA_ID, size, digest, config["variant"], context.source_locale, context.target_locale)
        facts = self._proof_cache.get(key)
        cold = facts is None
        if facts is None:
            self._cold_inspections += 1
            fresh = self.inspect(source, config)
            try:
                fresh_draft, _owned_fresh = capture_draft(fresh, self._proof_schema)
                facts = fresh_draft.finish(self.bundle._check)
            except Oversize:
                return self._checked_uncached(source, private, config)
            if self._digest(source) != (size, digest):
                fail("conflict", "Unity physical source changed during cold proof inspection")
            if facts != witness:
                fail("conflict", "Unity complete typed snapshot differs from the fresh source proof")
        elif facts != witness:
            fail("conflict", "Unity public or opaque snapshot differs from the private source proof")
        # Fresh full bytes bind every nested/opaque dependency. Repeat after the
        # graph validation and cache operation; no caller graph is operational.
        if self._digest(source) != (size, digest):
            fail("conflict", "Unity physical source changed during proof validation")
        if (self._context().source_locale, self._context().target_locale) != (context.source_locale, context.target_locale):
            fail("context", "Unity bundle context changed during proof validation")
        if cold:
            self._proof_cache.put(key, facts)
        return private

    def read_member(self, source, index, key, output, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "Unity bundle configuration cannot be captured safely") from error
        if type(key) is not str:
            fail("unknown_member", "Unity texture keys must be strings")
        fresh = self.checked(source, index, config)
        member = fresh.member(key)
        group = fresh.state.groups[member.state.group]
        reader = RangeReader(source, self.bundle, fresh.state.bundle_index)
        nodes = self.streams(reader, fresh.state.bundle_index)
        params = self.group_config(group, fresh.state.bundle_index)
        if _aliases(source, output):
            fail("stream", "Unity texture output must differ from source")
        self.package.project(nodes, group.texture_index.member(member.state.member_key), output)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config = capture_configuration(config)
            replacements = capture_mapping(replacements)
        except ValueError as error:
            raise GameAssetError("mapping", "Unity bundle inputs cannot be captured safely") from error
        fresh = self.checked(source, index, config)
        if not isinstance(replacements, Mapping) or any(type(key) is not str for key in replacements):
            fail("unknown_member", "Unity texture rebuild requires a literal stable-key map")
        if _aliases(source, output):
            fail("stream", "Unity texture native output must differ from source")
        for key in replacements:
            fresh.member(key)
        reader = RangeReader(source, self.bundle, fresh.state.bundle_index)
        nodes = self.streams(reader, fresh.state.bundle_index)
        grouped = {}
        for key, incoming in replacements.items():
            member = fresh.member(key)
            if _aliases(incoming, source) or _aliases(incoming, output) or _size(incoming) != member.size:
                fail("stream", "Unity texture replacement must be a separate fixed-layout stream")
            raw = self.package.serialized.read(incoming, 0, member.size)
            if raw != self.package.serialized.read(incoming, 0, member.size) or _size(incoming) != member.size:
                fail("conflict", "Unity texture replacement changed while freezing")
            group = fresh.state.groups[member.state.group]
            native = group.texture_index.member(member.state.member_key)
            entry = native.state
            if not raw.startswith(entry.prefix) or not raw.endswith(entry.tail):
                fail("metadata", "Unity texture replacement changed native metadata")
            expected = BytesIO()
            self.package.project(nodes, native, expected)
            if raw != expected.getvalue():
                if entry.layout.stream_path:
                    fail("stream_write_unsupported", "Cannot safely change streamed textures until a structure-preserving writer is available")
                grouped.setdefault(member.state.group, {})[entry.object_key] = BytesIO(raw)
        self.checked(source, index, config)
        with ExitStack() as owned:
            node_changes = {}
            for group_number, objects in grouped.items():
                group = fresh.state.groups[group_number]
                asset = fresh.state.bundle_index.member(group.asset_key)
                sink = owned.enter_context(tempfile.SpooledTemporaryFile(max_size=2*1024**2))
                self.package.serialized.rebuild(nodes[asset.name], group.texture_index.state.asset_index, objects, sink,
                    self.package.serialized_config(self.group_config(group, fresh.state.bundle_index)))
                if _size(sink) > MAX_MEMBER:
                    fail("limit", "Changed Unity serialized node exceeds256MiB")
                node_changes[group.asset_key] = sink
            self.bundle.rebuild(source, fresh.state.bundle_index, node_changes, output, {"variant": BUNDLE})
        self.checked(source, index, config)
