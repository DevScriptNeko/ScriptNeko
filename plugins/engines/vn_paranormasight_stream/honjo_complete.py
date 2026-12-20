# SPDX-License-Identifier: GPL-3.0-only
"""Qualified raw/BC/Crunch graph in the private Honjo Unity 2021 large sidecar."""

from collections.abc import Mapping
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import pack as number
from tempfile import SpooledTemporaryFile
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from plugins.vn_unity_container.archive import _aliases, _size, _write, _same
from plugins.vn_unity_container.circus_storage import BLOCK, HEADER, STORAGE, NODE, pack
from plugins.vn_unity_container.freeze import configuration, mapping
from .honjo_large import HonjoLargeLeaf, HonjoLargeBundle, LIMIT
from .honjo_crunch_meta import describe, replace_stream
from plugins.vn_unity_container.offset_archive import OffsetArchive
from plugins.vn_unity_container.projection import Projection
from plugins.vn_unity_container import native_crunch
from .honjo_archives import HonjoBc3


class HonjoCompleteBc3(HonjoBc3):
    codec_id = "vn_paranormasight_stream:honjo-complete-bc3"
    variant = "honjo-unity2021-complete-bc3-empty-stream-v1"

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 16) or any(tail):
            raise GameAssetError(
                "variant", "Preserve exact native Honjo empty StreamingInfo"
            )


def fail(code, message):
    raise GameAssetError(code, message)


class HonjoVariableBundle(HonjoLargeBundle):
    def rebuild_pair(self, source, state, cab, resource, output):
        self._output(source, output)
        cab_size, res_size = _size(cab), _size(resource)
        if (
            cab_size <= 0
            or res_size < state.nodes[1].size
            or cab_size + res_size > LIMIT
        ):
            fail(
                "limit", "Honjo native CAB/resource growth exceeds its private bound"
            )
        with SpooledTemporaryFile(max_size=2 * 1024**2) as spool:
            table = []
            for stream, count in ((cab, cab_size), (resource, res_size)):
                for at in range(0, count, BLOCK):
                    self._check()
                    raw = self._read(stream, at, min(BLOCK, count - at))
                    encoded = pack(raw)
                    flag = 3
                    if len(encoded) >= len(raw):
                        encoded, flag = raw, 0
                    if self._decode(encoded, len(raw), flag, BLOCK) != raw:
                        fail(
                            "compression",
                            "Honjo variable native block failed exact decode",
                        )
                    table.append((len(raw), len(encoded), flag))
                    _write(spool, encoded)
            old_cab, old_res = state.nodes
            from dataclasses import replace

            nodes = (
                replace(old_cab, size=cab_size),
                replace(old_res, offset=cab_size, size=res_size),
            )
            metadata = (
                bytes(16)
                + number(">I", len(table))
                + b"".join(STORAGE.pack(*b) for b in table)
                + number(">I", 2)
                + b"".join(
                    NODE.pack(n.offset, n.size, n.flags) + n.name + b"\0" for n in nodes
                )
            )
            encoded = pack(metadata)
            prefix = bytearray(state.prefix)
            data_at = len(prefix) + len(state.header_padding) + len(encoded)
            padding = bytes(-data_at % 16)
            count = data_at + len(padding) + _size(spool)
            HEADER.pack_into(
                prefix,
                state.size_field,
                count,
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
                    (spool, 0, _size(spool)),
                ]
            )
            fresh = self.inspect(plan)
            if fresh.state.nodes != nodes:
                fail("geometry", "Honjo variable plan changed node identities")
            for raw in self._blocks(plan, 0, count):
                _write(output, raw)


@dataclass(frozen=True)
class Entry:
    native_key: str
    metadata: bytes
    layout: object
    info: object
    digest: bytes


@dataclass(frozen=True)
class Snapshot:
    base: ArchiveIndex
    crunch: tuple


class HonjoCompleteLeaf:
    api_version, version, can_write = 1, "1.0.0", True
    batch_read_api_version = 1
    codec_id = "vn_paranormasight_stream:honjo-complete-large-native"
    variant = "honjo-unity2021-complete-large-native-v1"

    base_type = HonjoLargeLeaf
    writer_type = HonjoVariableBundle

    def __init__(self, cancellation=None):
        self.base = self.base_type(cancellation)
        self.writer = self.writer_type(cancellation)

    def validate_config(self, cfg):
        if not isinstance(cfg, Mapping) or dict(cfg) != {"variant": self.variant}:
            fail("config", "Select the exact complete native Honjo large variant")

    @property
    def base_config(self):
        return {"variant": self.base.variant}

    def inspect(self, source, cfg):
        self.validate_config(cfg)
        base = self.base.inspect(source, self.base_config)
        streams = self.base.streams(source, base.state.outer)
        cab, resource = streams
        serialized = self.base.inner.serialized
        native = base.state.inner.state.asset_index
        members = list(base.members)
        entries = []
        for m in native.members:
            if m.state.class_id != 28:
                continue
            at = native.state.data_offset + m.state.relative_offset
            if m.size > 73728:
                continue  # Qualified inline raw images already exposed by base.
            raw = serialized.read(streams[cab], at, m.size)
            layout = describe(raw)
            if layout is None:
                continue
            if layout.resource not in (
                resource,
                f"archive:/{cab}/{resource}",
                f"archive:/{resource}",
            ) or layout.pixel_offset + layout.pixel_size > _size(streams[resource]):
                fail(
                    "bounds",
                    "Native Honjo Crunch references an unqualified resource range",
                )
            crn = serialized.read(
                streams[resource], layout.pixel_offset, layout.pixel_size
            )
            info = native_crunch.inspect(crn)
            if (info.width, info.height, info.levels, info.native_format) != (
                layout.width,
                layout.height,
                layout.mips,
                29,
            ):
                fail("geometry", "Honjo native Crunch metadata and payload disagree")
            key = "crunch-" + m.key
            entry = Entry(m.key, raw, layout, info, sha256(crn).digest())
            entries.append((key, entry))
            members.append(
                ArchiveMember(
                    key,
                    m.name.removesuffix(".texture2d") + ".crunch.texture2d",
                    len(crn),
                    entry,
                )
            )
        if not entries:
            fail("variant", "Complete Honjo variant needs its native Crunch graph")
        return ArchiveIndex(
            self.codec_id, tuple(members), Snapshot(base, tuple(entries))
        )

    def checked(self, source, index, cfg):
        fresh = self.inspect(source, cfg)
        if not _same(fresh, index):
            fail("conflict", "Complete native Honjo source or snapshot changed")
        return fresh

    def read_member(self, source, index, key, output, cfg):
        self.read_members(source, index, (key,), lambda _: nullcontext(output), cfg)

    def read_members(self, source, index, keys, opened, cfg):
        fresh = self.checked(source, index, cfg)
        if (
            type(keys) is not tuple
            or any(type(k) is not str for k in keys)
            or len(keys) > len(fresh.members)
            or len(set(keys)) != len(keys)
            or not callable(opened)
        ):
            fail("key", "Select known distinct Honjo native members")
        crunch = dict(fresh.state.crunch)
        streams = self.base.streams(source, fresh.state.base.state.outer)
        _, resource = streams
        for key in keys:
            fresh.member(key)
            with opened(key) as out:
                if _aliases(source, out):
                    fail("stream", "Honjo native output aliases source")
                if key not in crunch:
                    self.base.inner.project(streams, fresh.state.base.member(key), out)
                    continue
                e = crunch[key]
                for raw in self.base.inner.serialized.blocks(
                    streams[resource], e.layout.pixel_offset, e.layout.pixel_size
                ):
                    _write(out, raw)
        self.checked(source, index, cfg)

    def rebuild(self, source, index, replacements, output, cfg):
        try:
            cfg, replacements = configuration(cfg), mapping(replacements)
        except ValueError as e:
            raise GameAssetError(
                "mapping", "Invalid complete Honjo replacements"
            ) from e
        fresh = self.checked(source, index, cfg)
        self.writer._output(source, output)
        crunch = dict(fresh.state.crunch)
        base = {}
        crn = {}
        for key, incoming in replacements.items():
            member = fresh.member(key)
            if _aliases(source, incoming) or _aliases(output, incoming):
                fail("stream", "Honjo replacement aliases source or output")
            if key not in crunch:
                base[key] = incoming
                continue
            if not 64 <= _size(incoming) <= 128 * 1024**2:
                fail("limit", "Native Crunch replacement exceeds bounds")
            raw = self.writer._read(incoming, 0, _size(incoming))
            entry = crunch[key]
            if native_crunch.inspect(raw) != entry.info:
                fail("geometry", "Native Crunch edit changed geometry or identity")
            if sha256(raw).digest() != entry.digest:
                crn[key] = raw
        if not crn:
            self.base.rebuild(source, fresh.state.base, base, output, self.base_config)
            return
        with ExitStack() as stack:
            staged = stack.enter_context(SpooledTemporaryFile(max_size=2 * 1024**2))
            self.base.rebuild(source, fresh.state.base, base, staged, self.base_config)
            stage = self.base.inspect(staged, self.base_config)
            streams = self.base.streams(staged, stage.state.outer)
            cab, resource = streams
            new_resource = stack.enter_context(
                SpooledTemporaryFile(max_size=2 * 1024**2)
            )
            serial = self.base.inner.serialized
            for raw in serial.blocks(streams[resource], 0, _size(streams[resource])):
                _write(new_resource, raw)
            edits = {}
            for key, payload in crn.items():
                entry = crunch[key]
                _write(new_resource, bytes(-new_resource.tell() % 16))
                offset = new_resource.tell()
                _write(new_resource, payload)
                edits[entry.native_key] = BytesIO(
                    replace_stream(entry.metadata, entry.layout, offset, len(payload))
                )
            new_cab = stack.enter_context(SpooledTemporaryFile(max_size=2 * 1024**2))
            serial.rebuild(
                streams[cab],
                stage.state.inner.state.asset_index,
                edits,
                new_cab,
                dict(
                    variant="serialized-v17-v21-v22-windows-little-v1",
                    unity_version="2021.3.8f1",
                ),
            )
            self.writer.rebuild_pair(
                staged, stage.state.outer.state, new_cab, new_resource, output
            )
        self.checked(source, index, cfg)


class HonjoCompleteArchive(OffsetArchive):
    codec_id = "vn_paranormasight_stream:honjo-complete-texture-archive"
    variant = "honjo-unity2021-offset-complete-large-v1"
    padding_alignment = 4

    def __init__(self, cancellation=None):
        leaf = HonjoCompleteLeaf(cancellation)
        super().__init__(leaf, {"variant": leaf.variant}, cancellation)
