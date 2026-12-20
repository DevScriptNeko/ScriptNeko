# SPDX-License-Identifier: GPL-3.0-only
"""Bounded exact-build EN LocaData and raw texture package."""
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from scriptneko.sdk import native_context_to_dict
from .archive import _aliases
from .snapshot import same
from .freeze import mapping as capture_mapping
from .unbound_plus_package import PrimaryPlus as SerializedTexturePackageCodec
from .alpha_mask import AlphaMask
from .inline_empty_stream import InlineEmptyStream
from .texture import RawTextureCodec, VARIANT as IMAGE
from .unbound_plus_i2_composition import (ASSET, RESOURCE, CONTEXT, LIMIT, TEXTURE_CONFIG,
                                        qualify, rebuild, source_map)
from .unbound_i2_format import UnboundI2, VARIANT as LOCA

ID = "vn_unity_container:unbound-i2-extended-package"
VARIANT = "unbound-i2-en-2020-3-exact-pair-v1"
LOCA_KEY = "loca-en"
LOCA_NAME = "dialogue/en.loca"
IMAGE_CONFIG = {"variant": IMAGE, "unity_version": "2020.3.31f1"}
LOCA_CONFIG = {"variant": LOCA}


def fail(code, message):
    raise GameAssetError(code, message)


def config_check(config, context):
    try:
        if (not isinstance(config, Mapping) or tuple(config) != ("variant",)
                or type(config["variant"]) is not str or config["variant"] != VARIANT
                or tuple(config) != ("variant",) or config["variant"] != VARIANT):
            fail("config", "Select the exact Unbound English package")
        if native_context_to_dict(context)["source_locale"] != "en":
            fail("context", "English source locale is required")
    except (KeyError, RuntimeError, TypeError) as error:
        raise GameAssetError("config", "Package configuration changed") from error


def read_bounded(stream, limit=LIMIT):
    try:
        stream.seek(0, 2)
        size = stream.tell()
        if type(size) is not int or not 0 <= size <= limit:
            fail("limit", "Package stream exceeds the research budget")
        stream.seek(0)
        data = bytearray()
        while len(data) < size:
            chunk = stream.read(min(65536, size - len(data)))
            if type(chunk) is not bytes or not chunk:
                fail("stream", "Package stream returned an incomplete byte block")
            data.extend(chunk)
        stream.seek(0, 2)
        if stream.tell() != size:
            fail("conflict", "Package stream size changed")
        return bytes(data)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "Package requires stable seekable binary streams") from error


def write_chunks(output, data):
    for start in range(0, len(data), 65536):
        part = data[start:start + 65536]
        if output.write(part) != len(part):
            fail("stream", "Output rejected a complete byte block")


def capture(sources, *, resource_limit=LIMIT):
    if not isinstance(sources, Mapping) or set(sources) != {ASSET, RESOURCE}:
        fail("sources", "Select the exact asset and resource pair")
    try:
        streams = {name: sources[name] for name in (ASSET, RESOURCE)}
        if _aliases(streams[ASSET], streams[RESOURCE]):
            fail("stream", "Native sources must be independent")
        def read(name):
            return read_bounded(streams[name], limit=LIMIT if name == ASSET else resource_limit)
        values = {name: read(name) for name in streams}
        if (set(sources) != set(streams) or any(sources[name] is not streams[name] for name in streams)
                or any(read(name) != values[name] for name in streams)):
            fail("conflict", "Native sources changed during capture")
        return streams, values
    except (KeyError, RuntimeError, TypeError) as error:
        raise GameAssetError("sources", "Package source mapping changed") from error


@dataclass(frozen=True)
class Snapshot:
    qualified: object
    image_index: ArchiveIndex
    language: tuple


class UnboundI2Plus:
    api_version = 2
    codec_id = ID
    version = "1.0.0"
    can_write = True
    batch_read_api_version = 1
    config_check = staticmethod(config_check)
    format_factory = UnboundI2
    format_config = LOCA_CONFIG
    native_rebuild = staticmethod(rebuild)
    capture_sources = staticmethod(capture)
    qualify_native = staticmethod(qualify)
    source_map_native = staticmethod(source_map)

    def validate_config(self, config):
        self.config_check(config, CONTEXT)

    def validate_context(self, config, *, context):
        self.config_check(config, context)

    def inspect(self, sources, config, *, context):
        self.config_check(config, context)
        _, captured = self.capture_sources(sources)
        try:
            qualified = self.qualify_native(captured[ASSET], captured[RESOURCE], 1681, context)
            streams = self.source_map_native(captured[ASSET], captured[RESOURCE])
            native = SerializedTexturePackageCodec().inspect(streams, TEXTURE_CONFIG, context=context)
            self.format_factory().parse(qualified.original_text, self.format_config)
        except GameAssetError:
            raise
        except Exception as error:
            raise GameAssetError("variant", "Selected native English package is unsupported") from error
        if tuple(member.key for member in native.members) != qualified.image_keys:
            fail("conflict", "Texture selection changed during capture")
        # Alpha8 is exposed as a grayscale mask; the game shader and
        # its final RGB rendering have not been verified.
        editable_images = native.members
        members = (ArchiveMember(LOCA_KEY, LOCA_NAME, len(qualified.original_text)),) + editable_images
        language = tuple(native_context_to_dict(context).items())
        self.config_check(config, context)
        return ArchiveIndex(self.codec_id, members, Snapshot(qualified, native, language))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail("conflict", "Native package snapshot changed")
        return fresh

    @classmethod
    def body(cls, snapshot, key):
        if key == LOCA_KEY:
            return snapshot.qualified.original_text
        member = snapshot.image_index.member(key)
        data = BytesIO()
        q = snapshot.qualified
        SerializedTexturePackageCodec().project(cls.source_map_native(q.asset, q.resource), member, data)
        return data.getvalue()

    def read_member(self, sources, index, key, output, config, *, context):
        fresh = self.checked(sources, index, config, context)
        if type(key) is not str or key not in {m.key for m in fresh.members}:
            fail("unknown_member", "Unknown package member")
        if any(_aliases(stream, output) for stream in sources.values()):
            fail("stream", "Package outputs must be independent")
        raw = self.body(fresh.state, key)
        write_chunks(output, raw)
        self.checked(sources, index, config, context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        fresh = self.checked(sources, index, config, context)
        known = {m.key for m in fresh.members}
        if type(keys) not in (tuple, list):
            fail("unknown_member", "Exact tuple or list of member keys is required")
        original_keys = keys
        keys = tuple(keys)
        if any(type(k) is not str or k not in known for k in keys) or len(set(keys)) != len(keys):
            fail("unknown_member", "Invalid or duplicate member keys")
        for key in keys:
            raw = self.body(fresh.state, key)
            with open_output(key) as output:
                if any(_aliases(stream, output) for stream in sources.values()):
                    fail("stream", "Package outputs must be independent")
                write_chunks(output, raw)
        if tuple(original_keys) != keys:
            fail("conflict", "Requested member keys changed during callbacks")
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.checked(sources, index, config, context)
        try:
            changes_map = capture_mapping(replacements, len(fresh.members) + 1)
            output_map = capture_mapping(outputs, 3)
            if (set(output_map) != {ASSET, RESOURCE} or any(k not in {m.key for m in fresh.members} for k in changes_map)):
                fail("sources", "Unknown replacement or output")
            def mapping_unchanged(original, captured):
                return len(original) == len(captured) and all(key in original and original[key] is stream for key, stream in captured.items())
            if not mapping_unchanged(replacements, changes_map) or not mapping_unchanged(outputs, output_map):
                fail("conflict", "Package mappings changed during capture")
            frozen = {key: read_bounded(stream) for key, stream in changes_map.items()}
            if any(_aliases(a, b) for a in sources.values() for b in output_map.values()) or _aliases(output_map[ASSET], output_map[RESOURCE]):
                fail("stream", "Package outputs must be independent")
            if any(_aliases(a, b) for a in changes_map.values() for b in list(sources.values()) + list(output_map.values())):
                fail("stream", "Replacements must be independent")
            for output in output_map.values():
                output.seek(0, 2)
                if output.tell() != 0:
                    fail("stream", "Package outputs must be empty")
            text = frozen.get(LOCA_KEY)
            if text is not None:
                loca = self.format_factory()
                before, after = loca.parse(fresh.state.qualified.original_text, self.format_config), loca.parse(text, self.format_config)
                if tuple(u.key for u in before.units) != tuple(u.key for u in after.units):
                    fail("variant", "English line identities changed")
                changes = {a.key: b.source for a, b in zip(before.units, after.units, strict=True) if a.source != b.source}
                if loca.render(before, changes, self.format_config) != text:
                    fail("variant", "Protected English data changed")
            image_changes = {key: value for key, value in frozen.items() if key != LOCA_KEY}
            for key, value in image_changes.items():
                name = fresh.member(key).name
                codec = InlineEmptyStream() if name.startswith('inline-tail/') else AlphaMask() if name.startswith('alpha-mask/') else RawTextureCodec()
                original = self.body(fresh.state, key)
                left, right = codec.decode(original, IMAGE_CONFIG), codec.decode(value, IMAGE_CONFIG)
                if tuple(frame.frame_id for frame in left.frames) != tuple(frame.frame_id for frame in right.frames):
                    fail("variant", "Texture view identities changed")
                changes = {a.frame_id: b.png for a, b in zip(left.frames, right.frames, strict=True) if a.png != b.png}
                if codec.encode(left, changes, IMAGE_CONFIG) != value:
                    fail("variant", "Texture metadata or protected bytes changed")
            result_asset, result_resource = self.native_rebuild(fresh.state.qualified, text, image_changes, context=context)
            self.checked(sources, index, config, context)
            if (not mapping_unchanged(replacements, changes_map) or not mapping_unchanged(outputs, output_map)
                    or any(read_bounded(changes_map[key]) != value for key, value in frozen.items())):
                fail("conflict", "Replacement changed during output preparation")
            for name, data in ((ASSET, result_asset), (RESOURCE, result_resource)):
                output_map[name].seek(0)
                write_chunks(output_map[name], data)
            self.checked(sources, index, config, context)
            if (not mapping_unchanged(replacements, changes_map) or not mapping_unchanged(outputs, output_map)
                    or any(read_bounded(changes_map[key]) != value for key, value in frozen.items())):
                fail("conflict", "Package mappings or replacements changed during output")
        except GameAssetError:
            raise
        except Exception as error:
            raise GameAssetError("variant", "Native package edit is unsupported") from error

