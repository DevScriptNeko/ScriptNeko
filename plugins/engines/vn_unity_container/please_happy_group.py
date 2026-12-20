# SPDX-License-Identifier: GPL-3.0-only
"""Private combined native images/scripts/UI for one owned physical Unity bundle."""

from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import tempfile, threading
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write
from .snapshot import same
from .freeze import mapping, configuration
from .please_happy_graphics import PleaseHappyBundle, PleaseHappyStorage, UNITY
from .please_happy_script import PleaseHappyScriptLiterals, VARIANT as SCRIPT
from .please_happy_ui import (
    PleaseHappyManagedText,
    PleaseHappyInitialText,
    MANAGED_VARIANT,
    INITIAL_VARIANT,
)
from .serialized import SerializedArchiveCodec, VARIANT as SERIAL
from .bundle_textures import RangeReader, NodeStream
from .extended_bundle import VARIANT as STORAGE
from . import naninovel_script as schema

CID = "vn_unity_container:private-please-happy-combined-group"
VARIANT = "please-happy-reviewed-combined-native-group-v1"
CONFIG = {"variant": VARIANT}
SERIAL_CONFIG = {"variant": SERIAL, "unity_version": UNITY}


def fail(code, message):
    raise GameAssetError(code, message)


def codec_for(role):
    if role == "script":
        return PleaseHappyScriptLiterals(), {"variant": SCRIPT}
    if role == "managed":
        return PleaseHappyManagedText(), {"variant": MANAGED_VARIANT}
    if role == "initial":
        return PleaseHappyInitialText(), {"variant": INITIAL_VARIANT}
    fail("role", "Unknown reviewed native text role")


@dataclass(frozen=True)
class TextBinding:
    node: str
    key: str
    role: str
    envelope: bytes
    size: int
    digest: bytes
    name: str


@dataclass(frozen=True)
class Binding:
    kind: str
    key: str


@dataclass(frozen=True)
class Snapshot:
    graphics: object
    texts: tuple


class PleaseHappyGroup:
    api_version = 1
    batch_read_api_version = 1
    version = "1.0.0"
    can_write = True
    codec_id = CID

    def __init__(self, plan, root_ui, cancellation=None):
        self.plan = dict(plan)
        self.root_ui = root_ui
        self.cancellation = cancellation
        self.graphics = PleaseHappyBundle(cancellation)
        self.storage = PleaseHappyStorage(cancellation)
        self.serialized = SerializedArchiveCodec(cancellation)
        self.active = threading.local()

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        try:
            cfg = configuration(config)
        except ValueError as e:
            raise GameAssetError(
                "config", "Unstable reviewed native group configuration"
            ) from e
        if dict(cfg) != CONFIG:
            fail("config", "Select the reviewed combined native group")

    def node_streams(self, source, outer):
        reader = RangeReader(source, self.storage, outer)
        return {n.name: NodeStream(reader, n.state) for n in self.storage.nodes(outer)}

    def add_text(self, node, index, member, role, stream):
        envelope = schema.read_native_trees(index, member) if role == "script" else b""
        raw = self.serialized.read(
            stream, index.state.data_offset + member.state.relative_offset, member.size
        )
        codec, cfg = codec_for(role)
        doc = codec.parse(envelope + raw, cfg)
        if not doc.units:
            return None
        name = f'text/{role}/{node.replace("/","_")}-{member.key}.native'
        return TextBinding(
            node, member.key, role, envelope, member.size, sha256(raw).digest(), name
        )

    def inspect(self, source, config):
        self.validate_config(config)
        self.check()
        graphics = self.graphics.inspect(source, {"variant": self.graphics.variant})
        if len(graphics.members) != self.plan["images"]:
            fail("variant", "Reviewed positive texture inventory changed")
        nodes = self.node_streams(source, graphics.state.bundle_index)
        texts = []
        script_count = 0
        ui = {}
        if self.plan["source"].endswith("/data.unity3d"):
            for role, items in [
                ("managed", self.root_ui["managed"]),
                ("initial", self.root_ui["initial"]),
            ]:
                for item in items:
                    ui[(item["node"], item["key"])] = role
        for node in self.storage.nodes(graphics.state.bundle_index):
            if node.state.flags != 4:
                continue
            stream = nodes[node.name]
            index = self.serialized.inspect(stream, SERIAL_CONFIG)
            for member in index.members:
                self.check()
                role = ui.get((node.name, member.key))
                if self.plan["script"] and member.state.class_id == 114:
                    if role is not None:
                        fail("role", "Native script and UI ownership overlap")
                    role = "script"
                    script_count += 1
                if role is None:
                    continue
                if member.state.class_id != (49 if role == "managed" else 114):
                    fail("role", "Reviewed native text object class changed")
                binding = self.add_text(node.name, index, member, role, stream)
                if binding is not None:
                    texts.append(binding)
        if script_count != int(self.plan["script"]):
            fail("variant", "Reviewed native Script object count changed")
        members = [
            ArchiveMember(
                "image:" + m.key, "image/" + m.name, m.size, Binding("image", m.key)
            )
            for m in graphics.members
        ]
        for ordinal, b in enumerate(texts):
            members.append(
                ArchiveMember(
                    f"text:{ordinal}",
                    b.name,
                    b.size + len(b.envelope),
                    Binding("text", str(ordinal)),
                )
            )
        self.graphics.checked(source, graphics, {"variant": self.graphics.variant})
        return ArchiveIndex(CID, tuple(members), Snapshot(graphics, tuple(texts)))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if type(index) is not ArchiveIndex or not same(index, fresh):
            fail("snapshot", "Native group source or typed index changed")
        return fresh

    def text_bytes(self, nodes, binding, indices):
        if binding.node not in indices:
            indices[binding.node] = self.serialized.inspect(
                nodes[binding.node], SERIAL_CONFIG
            )
        index = indices[binding.node]
        member = index.member(binding.key)
        raw = self.serialized.read(
            nodes[binding.node],
            index.state.data_offset + member.state.relative_offset,
            member.size,
        )
        if len(raw) != binding.size or sha256(raw).digest() != binding.digest:
            fail("conflict", "Native localization object changed")
        return binding.envelope + raw

    def read_member(self, source, index, key, output, config):
        self.read_members(
            source, index, (key,), lambda key: nullcontext(output), config
        )

    def read_members(self, source, index, keys, opened, config):
        if getattr(self.active, "reading", False):
            fail("batch", "Native group batch callbacks cannot reenter")
        self.active.reading = True
        try:
            fresh = self.checked(source, index, config)
            if (
                type(keys) not in (tuple, list)
                or len(keys) > len(fresh.members)
                or not callable(opened)
            ):
                fail("batch", "Native group needs bounded ordered keys")
            keys = tuple(keys)
            if any(type(k) is not str for k in keys) or len(set(keys)) != len(keys):
                fail("batch", "Native group keys must be unique strings")
            chosen = tuple(fresh.member(key) for key in keys)
            nodes = self.node_streams(source, fresh.state.graphics.state.bundle_index)
            indices = {}
            for member in chosen:
                self.check()
                with opened(member.key) as output:
                    if _aliases(source, output):
                        fail(
                            "stream", "Native group output aliases its original source"
                        )
                    if member.state.kind == "image":
                        item = fresh.state.graphics.member(member.state.key)
                        entry = item.state
                        native = fresh.state.graphics.state.groups[
                            entry.group
                        ].texture_index.member(entry.member_key)
                        self.graphics.package.project(nodes, native, output)
                    else:
                        _write(
                            output,
                            self.text_bytes(
                                nodes, fresh.state.texts[int(member.state.key)], indices
                            ),
                        )
            self.checked(source, index, config)
        finally:
            self.active.reading = False

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        try:
            changes = mapping(replacements)
        except ValueError as e:
            raise GameAssetError("mapping", "Unstable native group replacements") from e
        if _aliases(source, output) or _size(output) != 0:
            fail("stream", "Native group needs a separate empty output")
        fresh = self.checked(source, index, config)
        nodes = self.node_streams(source, fresh.state.graphics.state.bundle_index)
        indices = {}
        images = {}
        texts = {}
        for key, incoming in changes.items():
            self.check()
            member = fresh.member(key)
            if _aliases(incoming, source) or _aliases(incoming, output):
                fail("stream", "Native replacements alias source or output")
            if member.state.kind == "image":
                images[member.state.key] = incoming
                continue
            binding = fresh.state.texts[int(member.state.key)]
            size = _size(incoming)
            if not 8 <= size <= 4 * 1024**2:
                fail("limit", "Native text replacement exceeds its bounded projection")
            candidate = self.serialized.read(incoming, 0, size)
            if (
                self.serialized.read(incoming, 0, size) != candidate
                or _size(incoming) != size
            ):
                fail("conflict", "Native text replacement changed during capture")
            original = self.text_bytes(nodes, binding, indices)
            codec, cfg = codec_for(binding.role)
            before = codec.parse(original, cfg)
            after = codec.parse(candidate, cfg)
            if len(before.units) != len(after.units):
                fail("identity", "Native text unit count changed")
            targets = {
                b.key: b.source
                for a, b in zip(before.units, after.units, strict=True)
                if a.source != b.source
            }
            if codec.render(before, targets, cfg) != candidate:
                fail("identity", "Native source fields, controls or actors changed")
            if candidate != original:
                texts.setdefault(binding.node, {})[binding.key] = (
                    binding,
                    BytesIO(candidate[len(binding.envelope) :]),
                )
        self.checked(source, index, config)
        with ExitStack() as owned:

            def spool():
                return owned.enter_context(
                    tempfile.SpooledTemporaryFile(max_size=1024**2)
                )

            stage = source
            if images:
                stage = spool()
                self.graphics.rebuild(
                    source,
                    fresh.state.graphics,
                    images,
                    stage,
                    {"variant": self.graphics.variant},
                )
            if not texts:
                if stage is source and not images:
                    self.graphics.rebuild(
                        source,
                        fresh.state.graphics,
                        {},
                        output,
                        {"variant": self.graphics.variant},
                    )
                else:
                    for raw in self.serialized.blocks(stage, 0, _size(stage)):
                        _write(output, raw)
            else:
                outer = self.storage.inspect(stage)
                current = self.node_streams(stage, outer)
                replaced = {}
                for node, targets in texts.items():
                    current_index = self.serialized.inspect(
                        current[node], SERIAL_CONFIG
                    )
                    native_changes = {}
                    for key, (binding, incoming) in targets.items():
                        m = current_index.member(key)
                        raw = self.serialized.read(
                            current[node],
                            current_index.state.data_offset + m.state.relative_offset,
                            m.size,
                        )
                        if sha256(raw).digest() != binding.digest:
                            fail(
                                "conflict",
                                "Graphics stage changed an unrelated text object",
                            )
                        native_changes[key] = incoming
                    rewritten = spool()
                    self.serialized.rebuild(
                        current[node],
                        current_index,
                        native_changes,
                        rewritten,
                        SERIAL_CONFIG,
                    )
                    node_key = next(
                        n.key for n in self.storage.nodes(outer) if n.name == node
                    )
                    replaced[node_key] = rewritten
                self.storage.rebuild(stage, outer, replaced, output)
        self.checked(source, index, config)
