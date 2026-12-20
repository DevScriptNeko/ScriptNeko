# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed local native graph: shared images, English scripts, UI and enabled CRCs."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import json, os, tempfile, threading
from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    GameAssetError,
    NativePackageContext,
    native_context_to_dict,
)
from .archive import _size, _write
from .snapshot import same
from .freeze import mapping, configuration
from .please_happy_group import PleaseHappyGroup, CONFIG as GROUP
from .please_happy_catalog import PleaseHappyCatalog

CID = "vn_unity_container:please-happy-complete-native-localization"
VARIANT = "please-happy-reviewed-complete-native-localization-v1"
CONFIG = {"variant": VARIANT}
SCOPE_SHA256 = "86eed087a0f15b04ae6bfc43e8355dcc54c794ebd14c53fe5a009717916b1b23"
CHUNK = 65536


def fail(code, message):
    raise GameAssetError(code, message)


def scope_data():
    raw = Path(__file__).with_name("please_happy_scope.json").read_bytes()
    if not 0 < len(raw) <= 256 * 1024 or sha256(raw).hexdigest() != SCOPE_SHA256:
        fail("scope", "Reviewed native Please Be Happy scope changed")
    return json.loads(raw)


def identity(stream):
    try:
        stat = os.fstat(stream.fileno())
        if stat.st_ino:
            return ("file", stat.st_dev, stat.st_ino)
    except AttributeError, OSError, ValueError:
        pass
    return ("object", id(stream))


def distinct(streams):
    seen = set()
    for stream in streams:
        key = identity(stream)
        if key in seen:
            fail("stream", "Native graph streams must be distinct")
        seen.add(key)


@dataclass(frozen=True)
class Binding:
    group: int
    key: str


@dataclass(frozen=True)
class Snapshot:
    groups: tuple
    files: tuple
    locales: tuple


class PleaseHappyNativePackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = CID
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.scope = scope_data()
        self.cancellation = cancellation
        self.groups = tuple(self.scope["groups"])
        self.readonly = tuple(sorted(self.scope["readonly"].items()))
        self.catalog_file = self.scope["catalog_file"]
        self.names = tuple(
            sorted(
                [g["source"] for g in self.groups]
                + [n for n, _ in self.readonly]
                + [self.catalog_file]
            )
        )
        if (
            len(set(self.names)) != len(self.names)
            or len(self.groups) != 466
            or sum(g["images"] for g in self.groups) != 2946
        ):
            fail("scope", "Reviewed native graph cardinality changed")
        self.children = tuple(
            PleaseHappyGroup(g, self.scope["root_ui"], cancellation)
            for g in self.groups
        )
        self.crc_cache = {}
        self.active = threading.local()

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as e:
            raise GameAssetError("config", "Unstable native graph config") from e
        if dict(value) != CONFIG:
            fail("config", "Select reviewed complete Please Be Happy native graph")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if (
            type(context) is not NativePackageContext
            or native_context_to_dict(context)["source_locale"] != "en"
        ):
            fail("context", "Reviewed native source language is English")

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        try:
            streams = mapping(sources, len(self.names))
        except ValueError as e:
            raise GameAssetError("mapping", "Unstable native graph source map") from e
        if set(streams) != set(self.names):
            fail("sources", "Every reviewed native graph file is required")
        distinct(streams.values())
        return streams

    def fingerprint(self, stream, maximum=8 * 1024**3):
        size = _size(stream)
        if not 0 < size <= maximum:
            fail("limit", "Native graph source exceeds its bound")
        digest = sha256()
        for at in range(0, size, CHUNK):
            self.check()
            stream.seek(at)
            raw = stream.read(min(CHUNK, size - at))
            if type(raw) is not bytes or len(raw) != min(CHUNK, size - at):
                fail("stream", "Native graph source changed while hashing")
            digest.update(raw)
        if _size(stream) != size:
            fail("conflict", "Native graph source extent changed")
        return size, digest.digest()

    def raw_catalog(self, stream):
        size = _size(stream)
        if not 1 <= size <= 4 * 1024**2:
            fail("limit", "Native graph catalogue exceeds4MiB")
        stream.seek(0)
        raw = stream.read(size)
        if type(raw) is not bytes or len(raw) != size or _size(stream) != size:
            fail("stream", "Native catalogue changed during read")
        return raw

    def stable(self, sources, files, context, locales):
        if tuple(native_context_to_dict(context).values()) != locales:
            fail("context", "Native graph language context changed")
        for name, size, digest in files:
            if self.fingerprint(sources[name]) != (size, digest):
                fail("conflict", "Native graph input bytes changed")
        if tuple(native_context_to_dict(context).values()) != locales:
            fail("context", "Native graph context changed during verification")

    def inspect(self, sources, config, *, context):
        streams = self.inputs(sources, config, context)
        loc = native_context_to_dict(context)
        locales = (loc["source_locale"], loc["target_locale"])
        files = {}
        indices = []
        members = []
        raw = self.raw_catalog(streams[self.catalog_file])
        catalog = PleaseHappyCatalog(raw, self.scope["catalog_template"])
        files[self.catalog_file] = (len(raw), sha256(raw).digest())
        for name, expected in self.readonly:
            size, digest = self.fingerprint(streams[name], 64 * 1024**2)
            if digest.hex() != expected:
                fail("loader", "Reviewed native loader/settings fingerprint changed")
            files[name] = (size, digest)
        for ordinal, (group, child) in enumerate(
            zip(self.groups, self.children, strict=True)
        ):
            self.check()
            name = group["source"]
            index = child.inspect(streams[name], GROUP)
            indices.append(index)
            native = index.state.graphics.state.bundle_index
            state = native.state
            files[name] = (state.size, state.source_sha256)
            if group["original_crc"] is not None:
                target = Path(name).name
                current = catalog.active[target]["options"]
                key = (name, state.source_sha256)
                if state.source_sha256.hex() == group["original_sha256"]:
                    crc = group["original_crc"]
                elif key in self.crc_cache:
                    crc = self.crc_cache[key]
                else:
                    crc = child.storage.virtual_crc32(streams[name], native)
                    if len(self.crc_cache) >= 1024:
                        self.crc_cache.clear()
                    self.crc_cache[key] = crc
                if (crc, state.size) != (current["m_Crc"], current["m_BundleSize"]):
                    fail(
                        "catalog_crc",
                        "Native bundle bytes do not match enabled catalogue CRC/size",
                    )
            for member in index.members:
                members.append(
                    ArchiveMember(
                        f"g{ordinal:04}:{member.key}",
                        f"group-{ordinal:04}/" + member.name,
                        member.size,
                        Binding(ordinal, member.key),
                    )
                )
        frozen = tuple((name, *files[name]) for name in self.names)
        self.stable(streams, frozen, context, locales)
        again = self.inputs(sources, config, context)
        if any(again[n] is not streams[n] for n in self.names):
            fail("mapping", "Native graph source mapping changed during inspection")
        return ArchiveIndex(
            CID, tuple(members), Snapshot(tuple(indices), frozen, locales)
        )

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if type(index) is not ArchiveIndex or not same(index, fresh):
            fail("snapshot", "Native graph index or source files changed")
        return fresh

    def finish(self, sources, streams, index, fresh, config, context):
        self.stable(streams, fresh.state.files, context, fresh.state.locales)
        now = self.inputs(sources, config, context)
        if any(now[n] is not streams[n] for n in self.names):
            fail("mapping", "Native graph source mapping changed")
        if not same(index, fresh):
            fail("snapshot", "Native graph typed snapshot changed")

    def read_member(self, sources, index, key, output, config, *, context):
        from contextlib import nullcontext

        self.read_members(
            sources,
            index,
            (key,),
            lambda key: nullcontext(output),
            config,
            context=context,
        )

    def read_members(self, sources, index, keys, opened, config, *, context):
        if getattr(self.active, "reading", False):
            fail("batch", "Native graph batch cannot reenter")
        self.active.reading = True
        try:
            streams = self.inputs(sources, config, context)
            fresh = self.checked(streams, index, config, context)
            if (
                type(keys) not in (tuple, list)
                or len(keys) > len(fresh.members)
                or not callable(opened)
            ):
                fail("batch", "Native graph requires bounded ordered keys")
            keys = tuple(keys)
            if any(type(k) is not str for k in keys) or len(set(keys)) != len(keys):
                fail("batch", "Native graph keys must be unique strings")
            selected = tuple(fresh.member(k) for k in keys)
            source_ids = {identity(s) for s in streams.values()}
            used = set()
            held = []

            @contextmanager
            def safe_open(key):
                with opened(key) as output:
                    marker = identity(output)
                    if marker in source_ids or marker in used:
                        fail(
                            "stream",
                            "Native batch output aliases an input or a previous output",
                        )
                    used.add(marker)
                    held.append(output)
                    yield output

            for ordinal, run in groupby(selected, key=lambda m: m.state.group):
                chosen = tuple(run)
                lookup = {m.state.key: m.key for m in chosen}
                name = self.groups[ordinal]["source"]
                self.children[ordinal].read_members(
                    streams[name],
                    fresh.state.groups[ordinal],
                    tuple(m.state.key for m in chosen),
                    lambda key: safe_open(lookup[key]),
                    GROUP,
                )
            self.finish(sources, streams, index, fresh, config, context)
        finally:
            self.active.reading = False

    def copy(self, source, output, size, expected=None):
        digest = sha256()
        for at in range(0, size, CHUNK):
            self.check()
            source.seek(at)
            raw = source.read(min(CHUNK, size - at))
            if type(raw) is not bytes or len(raw) != min(CHUNK, size - at):
                fail("stream", "Native copy changed extent")
            _write(output, raw)
            digest.update(raw)
        if (
            _size(source) != size
            or expected is not None
            and digest.digest() != expected
        ):
            fail("conflict", "Native bytes changed during graph copy")
        return digest.digest()

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams = self.inputs(sources, config, context)
        fresh = self.checked(streams, index, config, context)
        try:
            changes = mapping(replacements)
            sinks = mapping(outputs, len(self.names))
        except ValueError as e:
            raise GameAssetError(
                "mapping", "Unstable native graph replacement/output maps"
            ) from e
        if set(sinks) != set(self.names):
            fail("sources", "Every native graph output must be supplied")
        distinct([*streams.values(), *sinks.values(), *changes.values()])
        if any(_size(s) or s.tell() != 0 for s in sinks.values()):
            fail("stream", "Native graph outputs must be empty at position zero")
        grouped = {}
        for key, incoming in changes.items():
            member = fresh.member(key)
            grouped.setdefault(member.state.group, {})[member.state.key] = incoming
        raw = self.raw_catalog(streams[self.catalog_file])
        catalog = PleaseHappyCatalog(raw, self.scope["catalog_template"])
        updates = {}
        facts = {n: (size, digest) for n, size, digest in fresh.state.files}
        order = sorted(
            range(len(self.groups)),
            key=lambda i: (not self.groups[i]["source"].endswith("/data.unity3d"), i),
        )
        for ordinal in order:
            group, child = self.groups[ordinal], self.children[ordinal]
            self.check()
            name = group["source"]
            selected = grouped.get(ordinal, {})
            if not selected:
                self.copy(streams[name], sinks[name], *facts[name])
                continue
            with tempfile.SpooledTemporaryFile(max_size=1024**2) as stage:
                child.rebuild(
                    streams[name], fresh.state.groups[ordinal], selected, stage, GROUP
                )
                native = child.storage.inspect(stage)
                size = _size(stage)
                if group["original_crc"] is not None:
                    updates[Path(name).name] = (
                        child.storage.virtual_crc32(stage, native),
                        size,
                    )
                self.copy(stage, sinks[name], size, native.state.source_sha256)
        for name, _ in self.readonly:
            self.copy(streams[name], sinks[name], *facts[name])
        changed = catalog.update(updates)
        for at in range(0, len(changed), CHUNK):
            self.check()
            _write(sinks[self.catalog_file], changed[at : at + CHUNK])
        self.finish(sources, streams, index, fresh, config, context)
