# SPDX-License-Identifier: GPL-3.0-only
"""An ASAR and exact read-only Chromium runtime form one inseparable input."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from scriptneko.sdk import (
    ArchiveIndex,
    Cancellation,
    GameAssetError,
    NativeFile,
    NativePackageContext,
    native_context_to_dict,
)
from .archive import AsarArchiveCodec, length, alias as aliases
from hashlib import sha256
from .jpeg_png import VARIANT

CID = "vn_tyrano_electron:asar-qualified-chromium-image-loader"
ASAR_CONFIG = {"variant": "asar-packed-electron7-no-integrity-v1"}
LOADERS = MappingProxyType(
    {
        "MAMIYA.exe": "2efc00e050ec9deedec601244bda96d0038f6ddf2a1f26b3fc834e7573d5322b",
        "version": "327c740fb0330528b4dd4afd1ea7f32129ac9e2ebf14224c6702f87943006962",
    }
)


def fail(message, code="contract"):
    raise GameAssetError(code, message)


def capture(value, maximum):
    if not isinstance(value, Mapping) or not 0 <= len(value) <= maximum:
        fail("Expected a bounded native mapping")
    declared = len(value)
    result = {}
    budget = 0
    for ordinal, pair in enumerate(value.items()):
        if ordinal >= maximum or type(pair) not in (tuple, list) or len(pair) != 2:
            fail("Native mapping changed during capture")
        key, item = pair
        if type(key) is not str or not 1 <= len(key) <= 1024 or key in result:
            fail("Native mapping requires unique bounded text keys")
        budget += len(key)
        if budget > 2 * 1024**2:
            fail("Native mapping key budget exceeded", "limit")
        result[key] = item
    if len(result) != declared or len(value) != declared:
        fail("Native mapping changed during capture")
    return result


def configuration(value):
    config = capture(value, 2)
    if (
        set(config) != {"variant", "archive_file"}
        or type(config["variant"]) is not str
        or config["variant"] != VARIANT
    ):
        fail("Select the exact qualified image-loader package", "config")
    name = config["archive_file"]
    NativeFile(name)
    if name != "resources/app.asar" or name in LOADERS:
        fail("Qualified package requires its exact ASAR path", "config")
    return name


@dataclass(frozen=True, slots=True)
class Snapshot:
    archive_name: str
    native: ArchiveIndex


class QualifiedChromiumLoaderPackage:
    api_version = 2
    codec_id = CID
    version = "1.0.0"
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self.native = AsarArchiveCodec(self.cancellation)

    def copy(self, stream, offset, count, output=None):
        digest = sha256()
        for block in self.native.blocks(stream, offset, count):
            digest.update(block)
            if output is not None:
                self.native.write(output, block)
        return digest.digest()

    @staticmethod
    def validate_config(config):
        configuration(config)

    def validate_context(self, config, *, context):
        configuration(config)
        if type(context) is not NativePackageContext:
            fail("Explicit native context required", "context")
        native_context_to_dict(context)

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        name = configuration(config)
        streams = capture(sources, 3)
        if set(streams) != {name, *LOADERS}:
            fail(
                "Provide the ASAR and both required read-only runtime files", "sources"
            )
        values = list(streams.values())
        if any(aliases(a, b) for i, a in enumerate(values) for b in values[i + 1 :]):
            fail("Package input streams must be distinct", "stream")
        self.verify_loaders(streams)
        return streams, name

    def verify_loaders(self, streams):
        for name, expected in LOADERS.items():
            self.cancellation.check()
            stream = streams[name]
            size = length(stream)
            if not 0 < size <= 128 * 1024**2:
                fail("Image loader exceeds its qualified size bound", "limit")
            actual = self.copy(stream, 0, size)
            if actual.hex() != expected:
                fail(
                    "Image loader does not match the qualified vendor build",
                    "source_fingerprint",
                )

    def checked(self, index, name):
        if (
            type(index) is not ArchiveIndex
            or type(index.codec_id) is not str
            or index.codec_id != CID
            or type(index.api_version) is not int
            or index.api_version != 1
            or type(index.state) is not Snapshot
            or type(index.state.archive_name) is not str
            or index.state.archive_name != name
            or type(index.state.native) is not ArchiveIndex
            or index.members is not index.state.native.members
            or type(index._members_by_key) is not MappingProxyType
            or len(index._members_by_key) != len(index.members)
        ):
            fail("Qualified loader package snapshot changed", "index")
        if any(index._members_by_key.get(m.key) is not m for m in index.members):
            fail("Package member lookup changed", "index")
        return index.state.native

    def inspect(self, sources, config, *, context):
        streams, name = self.inputs(sources, config, context)
        native = self.native.inspect(streams[name], ASAR_CONFIG)
        result = ArchiveIndex(CID, native.members, Snapshot(name, native))
        self.verify_loaders(streams)
        return result

    def read_member(self, sources, index, member_key, output, config, *, context):
        streams, name = self.inputs(sources, config, context)
        native = self.checked(index, name)
        seal = index.state
        if any(aliases(output, s) for s in streams.values()):
            fail("Member output must be separate from all inputs", "stream")
        self.native.read_member(streams[name], native, member_key, output, ASAR_CONFIG)
        self.verify_loaders(streams)
        self.checked(index, name)
        if index.state is not seal:
            fail("Package snapshot changed during output", "index")

    def read_members(
        self, sources, index, member_keys, open_output, config, *, context
    ):
        from contextlib import contextmanager

        streams, name = self.inputs(sources, config, context)
        native = self.checked(index, name)
        seal = index.state
        if not callable(open_output):
            fail("Batch output factory must be callable")

        @contextmanager
        def guarded(key):
            with open_output(key) as output:
                if any(aliases(output, s) for s in streams.values()):
                    fail("Member output must be separate from all inputs", "stream")
                yield output

        if type(member_keys) not in (tuple, list) or len(member_keys) > 100000:
            fail("Batch keys must be a bounded ordered sequence", "unknown_member")
        keys = tuple(member_keys)
        if any(type(key) is not str for key in keys) or len(set(keys)) != len(keys):
            fail("Batch keys must be unique strings", "unknown_member")
        for key in keys:
            native.member(key)
        self.native.read_members(streams[name], native, keys, guarded, ASAR_CONFIG)
        self.verify_loaders(streams)
        self.checked(index, name)
        if index.state is not seal:
            fail("Package snapshot changed during output", "index")

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, name = self.inputs(sources, config, context)
        native = self.checked(index, name)
        seal = index.state
        outputs = capture(outputs, 3)
        changes = capture(replacements, 100000)
        if set(outputs) != set(streams):
            fail("Rebuild requires the exact three native outputs", "sources")
        inputs = [*streams.values(), *changes.values()]
        values = list(outputs.values())
        if any(aliases(out, source) for out in values for source in inputs) or any(
            aliases(a, b) for i, a in enumerate(values) for b in values[i + 1 :]
        ):
            fail(
                "Native output streams must be separate from every input and replacement",
                "stream",
            )
        for output in values:
            if length(output) != 0 or output.tell() != 0:
                fail("Native outputs must be empty at position zero", "stream")
        self.native.rebuild(streams[name], native, changes, outputs[name], ASAR_CONFIG)
        self.verify_loaders(streams)
        self.checked(index, name)
        for loader in LOADERS:
            size = length(streams[loader])
            copied = self.copy(streams[loader], 0, size, outputs[loader])
            if copied.hex() != LOADERS[loader]:
                fail("Loader changed while being copied", "source_fingerprint")
        self.verify_loaders(streams)
        self.checked(index, name)
        if index.state is not seal:
            fail("Package snapshot changed during rebuild", "index")
