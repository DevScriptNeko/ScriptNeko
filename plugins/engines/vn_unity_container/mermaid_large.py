# SPDX-License-Identifier: GPL-3.0-only
"""Private Unity6 texture sidecar; fixed pixel spans preserve opaque records."""

from collections.abc import Mapping
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
import re
from struct import pack as struct_pack
from tempfile import SpooledTemporaryFile

from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    GameAssetError,
    NativePackageContext,
)
from .archive import _aliases, _size, _write, _same, MAX_COUNT
from .bundle_textures import NodeStream, RangeReader
from .circus_storage import (
    BLOCK,
    CONFIG,
    CircusBundle,
    Patch,
    pack,
    HEADER,
    STORAGE,
    NODE,
)
from .freeze import configuration, mapping
from .mermaid_archives import MermaidTextureProjection, MermaidTextureLayout, UNITY
from .naninovel_texture import NaninovelBlockTexture
from .offset_archive import OffsetArchive
from .projection import Projection
from .texture_package import VARIANT as TEXTURE

LIMIT = 512 * 1024**2
CONTEXT = NativePackageContext("und", "und")


def fail(code, message):
    raise GameAssetError(code, message)


class MermaidLargeBundle(CircusBundle):
    storage_read_limit = BLOCK

    def inspect(self, source, config=CONFIG):
        outer = self._inspect(source, config, private_node_limit=LIMIT)
        s = outer.state
        player, at = self._string(source, 12)
        engine, _ = self._string(source, at)
        if (
            s.format != 8
            or s.flags != 0x243
            or any(s.metadata[:16])
            or any(s.header_padding + s.data_padding)
            or len(s.nodes) != 2
            or player != b"5.x.x"
            or engine != UNITY.encode("ascii")
        ):
            fail("variant", "Select the exact Mermaid Unity6 CAB/resS layout")
        cab, resource = s.nodes
        if (
            cab.offset != 0
            or cab.flags != 4
            or not re.fullmatch(rb"CAB-[0-9a-f]{32}", cab.name)
            or resource.flags != 0
            or resource.name != cab.name + b".resS"
            or cab.size != resource.offset
            or resource.offset + resource.size != s.expanded
            or not 256 * 1024**2 < resource.size <= LIMIT
            or s.expanded > LIMIT
        ):
            fail(
                "variant",
                "Mermaid large nodes must retain their exact paired native extent",
            )
        if not s.blocks or any(
            b.flags not in (0, 3) or not 0 < b.expanded <= BLOCK for b in s.blocks
        ):
            fail("variant", "Mermaid large data requires bounded raw/LZ4HC blocks")
        return outer

    def block(self, source, block):
        return self._decode(
            self._read(source, block.physical, block.stored),
            block.expanded,
            block.flags & 0x3F,
            self.storage_read_limit,
        )

    def rebuild_blocks(self, source, state, patches, output, new_node=None):
        self._output(source, output)
        if (
            new_node is not None
            or any(
                p.start < 0 or p.start >= p.end or p.end > state.expanded
                for p in patches
            )
            or any(a.end > b.start for a, b in zip(patches, patches[1:]))
        ):
            fail(
                "bounds",
                "Mermaid fixed pixel spans overlap or change the native extent",
            )
        if not patches:
            for raw in self._blocks(source, 0, state.size):
                _write(output, raw)
            return
        with SpooledTemporaryFile(max_size=2 * 1024**2) as spool:
            table, parts, pending = [], [], 0
            for block in state.blocks:
                self._check()
                start, end = block.virtual, block.virtual + block.expanded
                while pending < len(patches) and patches[pending].end <= start:
                    pending += 1
                candidate = None
                if pending < len(patches) and patches[pending].start < end:
                    original = self.block(source, block)
                    candidate = bytearray(original)
                    for patch in patches[pending:]:
                        if patch.start >= end:
                            break
                        begin, stop = max(start, patch.start), min(end, patch.end)
                        candidate[begin - start : stop - start] = self._read(
                            patch.stream,
                            patch.offset + begin - patch.start,
                            stop - begin,
                        )
                    if candidate == original:
                        candidate = None
                if candidate is None:
                    table.append((block.expanded, block.stored, block.flags))
                    parts.append((source, block.physical, block.stored))
                else:
                    method = 0 if block.expanded > BLOCK and block.flags == 0 else 3
                    encoded = bytes(candidate) if method == 0 else pack(bytes(candidate))
                    if self._decode(encoded, len(candidate), method, self.storage_read_limit) != candidate:
                        fail("compression", "Mermaid changed block failed exact decode")
                    at = spool.tell()
                    _write(spool, encoded)
                    parts.append((spool, at, len(encoded)))
                    table.append((len(candidate), len(encoded), method))
            if len(table) > MAX_COUNT:
                fail("limit", "Mermaid block directory exceeds its bound")
            metadata = (
                bytes(16)
                + struct_pack(">I", len(table))
                + b"".join(STORAGE.pack(*b) for b in table)
            )
            metadata += struct_pack(">I", len(state.nodes)) + b"".join(
                NODE.pack(n.offset, n.size, n.flags) + n.name + b"\0"
                for n in state.nodes
            )
            encoded = pack(metadata)
            prefix = bytearray(state.prefix)
            data_start = len(prefix) + len(state.header_padding) + len(encoded)
            padding = bytes(-data_start % 16) if state.flags & 0x200 else b""
            length = data_start + len(padding) + sum(p[2] for p in parts)
            HEADER.pack_into(
                prefix,
                state.size_field,
                length,
                len(encoded),
                len(metadata),
                state.flags,
            )
            plan = Projection(
                [
                    (bytes(prefix), 0, len(prefix)),
                    (state.header_padding, 0, len(state.header_padding)),
                    (encoded, 0, len(encoded)),
                    (padding, 0, len(padding)),
                    *parts,
                ]
            )
            fresh = self.inspect(plan).state
            if fresh.nodes != state.nodes or tuple(
                (b.expanded, b.stored, b.flags) for b in fresh.blocks
            ) != tuple(table):
                fail("geometry", "Mermaid plan changed native node or storage geometry")
            for raw in self._blocks(plan, 0, length):
                _write(output, raw)


class MermaidLargeProjection(MermaidTextureProjection):
    def inline_tail(self, source, offset, count):
        if count != 16:
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


class MermaidLargeRaw(MermaidTextureLayout, NaninovelBlockTexture):
    codec_id = "vn_unity_container:mermaid-large-raw"
    variant = "mermaid-unity6-large-raw-empty-stream-v1"
    family = "raw"

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 16) or any(tail):
            fail("variant", "Preserve exact Mermaid empty StreamingInfo")


@dataclass(frozen=True)
class Snapshot:
    outer: ArchiveIndex
    inner: ArchiveIndex


class MermaidLargeLeaf:
    api_version, version, can_write = 1, "1.0.0", True
    batch_read_api_version = 1
    codec_id = "vn_unity_container:mermaid-large-native"
    variant = "mermaid-unity6-large-fixed-pixels-v1"
    outer_type = MermaidLargeBundle
    projection_type = MermaidLargeProjection
    allow_empty = False
    unity_version = UNITY

    def __init__(self, cancellation=None):
        self.outer = self.outer_type(cancellation)
        self.inner = self.projection_type(cancellation)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": self.variant}:
            fail("config", "Select the exact Mermaid large texture variant")

    def streams(self, source, outer):
        reader = RangeReader(source, self.outer, outer)
        return {
            n.name.decode("ascii"): NodeStream(reader, n) for n in outer.state.nodes
        }

    def inspect(self, source, config):
        self.validate_config(config)
        outer = self.outer.inspect(source)
        streams = self.streams(source, outer)
        cab, resource = streams
        cfg = dict(
            variant=TEXTURE,
            unity_version=self.unity_version,
            asset_file=cab,
            resource_files=[resource],
            resource_aliases={
                f"archive:/{cab}/{resource}": resource,
                f"archive:/{resource}": resource,
            },
        )
        inner = self.inner.inspect(streams, cfg, context=CONTEXT)
        members = []
        ranges = []
        for member in inner.members:
            e = member.state
            if e.layout.native_format not in (1, 3, 4, 5, 14, 10, 12, 25):
                fail("variant", "Unknown Mermaid pixel encoding")
            ranges.append(
                (
                    outer.state.nodes[0 if e.pixel_file == cab else 1].offset
                    + e.pixel_offset,
                    e.layout.byte_count,
                )
            )
            name = (
                member.name
                if e.layout.native_format in (10, 12, 25)
                else member.name.removesuffix(".texture2d") + ".raw.texture2d"
            )
            members.append(ArchiveMember(member.key, name, member.size, e))
        ranges.sort()
        if (not members and not self.allow_empty) or any(
            a + n > b for (a, n), (b, _) in zip(ranges, ranges[1:])
        ):
            fail("overlap", "Mermaid qualified texture spans must be disjoint")
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(outer, inner))

    def checked(self, source, index, config):
        self.validate_config(config)
        if (
            type(index) is not ArchiveIndex
            or index.codec_id != self.codec_id
            or type(index.state) is not Snapshot
        ):
            fail("snapshot", "Expected original Mermaid large native index")
        s = index.state.outer.state
        if (
            _size(source) != s.size
            or self.outer._read(source, 0, len(s.prefix)) != s.prefix
            or self.outer._read(source, s.metadata_offset, len(s.encoded_metadata))
            != s.encoded_metadata
        ):
            fail("conflict", "Mermaid source metadata changed")
        return s

    def read_member(self, source, index, key, output, config):
        self.read_members(source, index, (key,), lambda _: nullcontext(output), config)

    def read_members(self, source, index, keys, open_output, config):
        self.checked(source, index, config)
        if (
            type(keys) is not tuple
            or any(type(k) is not str for k in keys)
            or len(keys) > len(index.members)
            or len(set(keys)) != len(keys)
            or not callable(open_output)
        ):
            fail("key", "Expected distinct known Mermaid texture members")
        streams = self.streams(source, index.state.outer)
        for key in keys:
            self.outer._check()
            with open_output(key) as out:
                if _aliases(source, out):
                    fail("stream", "Mermaid texture output aliases the source")
                self.inner.project(streams, index.member(key), out)
        self.checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config, replacements = configuration(config), mapping(replacements)
        except ValueError as e:
            raise GameAssetError(
                "mapping", "Invalid Mermaid native replacements"
            ) from e
        state = self.checked(source, index, config)
        self.outer._output(source, output)
        if not replacements:
            self.outer.rebuild_blocks(source, state, (), output)
            return
        fresh = self.inspect(source, config)
        if not _same(fresh, index):
            fail("conflict", "Mermaid derived native texture snapshot changed")
        with ExitStack() as stack:
            patches = []
            for key, incoming in replacements.items():
                if _aliases(source, incoming) or _aliases(output, incoming):
                    fail(
                        "stream",
                        "Mermaid replacement aliases a native source or output",
                    )
                m = fresh.member(key)
                e = m.state
                if (
                    _size(incoming) != m.size
                    or self.outer._read(incoming, 0, len(e.prefix)) != e.prefix
                    or (
                        e.tail
                        and self.outer._read(
                            incoming, m.size - len(e.tail), len(e.tail)
                        )
                        != e.tail
                    )
                ):
                    fail(
                        "geometry",
                        "Preserve Mermaid native metadata and exact pixel extent",
                    )
                spool = stack.enter_context(SpooledTemporaryFile(max_size=1024**2))
                for raw in self.outer._blocks(
                    incoming, len(e.prefix), e.layout.byte_count
                ):
                    _write(spool, raw)
                node = next(
                    n for n in state.nodes if n.name.decode("ascii") == e.pixel_file
                )
                start = node.offset + e.pixel_offset
                patches.append(Patch(start, start + e.layout.byte_count, spool, 0))
            self.outer.rebuild_blocks(
                source, state, tuple(sorted(patches, key=lambda p: p.start)), output
            )
        self.checked(source, index, config)


class MermaidLargeArchive(OffsetArchive):
    codec_id = "vn_unity_container:mermaid-large-texture-archive"
    variant = "mermaid-unity6-offset-large-fixed-pixels-v1"
    padding_alignment = 4

    def __init__(self, cancellation=None):
        leaf = MermaidLargeLeaf(cancellation)
        super().__init__(leaf, {"variant": leaf.variant}, cancellation)
