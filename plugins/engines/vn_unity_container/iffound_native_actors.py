"""Original English LocaData, immutable actor scenes and native textures.

SPDX-License-Identifier: GPL-3.0-only
"""

from collections import defaultdict
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from io import BytesIO
import os
import re
import tempfile

from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    FormatError,
    GameAssetError,
    NativePackageContext,
)
from .archive import _aliases, _size, _write
from .coffee2_stream_package import Unity2019StreamPackage
from .freeze import configuration, mapping
from .iffound_actor_facts import (
    scene_links,
    verify_scripts,
    CONFIG as SERIALIZED,
    VERSION,
)
from .iffound_controlled import (
    IfFoundControlledEnglish,
    IfFoundControlledLocales,
    LOCALIZED_VARIANT as LOCALIZED_TEXT,
    VARIANT as TEXT,
    projection,
    split,
)
from .iffound_locales import LOCALE_SLOTS
from .naninovel_texture import (
    NaninovelTextureLayout,
    NaninovelBc1Texture,
    NaninovelBc3Texture,
    NaninovelBlockTexture,
)
from .corpse_factory_texture import CorpseFactoryBc7
from .serialized import SerializedArchiveCodec

ID = "vn_unity_container:iffound-native-actors"
VARIANT = "iffound-native-en-actor-scenes-and-textures-v1"
LOCALIZED_ID = "vn_unity_container:iffound-native-actor-locales"
LOCALIZED_VARIANT = "iffound-native-localized-actor-scenes-and-textures-v1"
MAIN = "iffound_Data/resources.assets"
SCRIPTS = "iffound_Data/globalgamemanagers.assets"
TEXT_CONFIG = {"variant": TEXT}
SCENE = re.compile(r"iffound_Data/level(?:[0-9]|1[0-9]|2[0-5])\Z")
ASSET = re.compile(
    r"iffound_Data/(?:resources|sharedassets(?:[0-9]|1[0-9]|2[0-5]))\.assets\Z"
)


def fail(code, message):
    raise GameAssetError(code, message)


def stream_identities(stream):
    result = {("object", id(stream))}
    try:
        info = os.fstat(stream.fileno())
        if info.st_ino:
            result.add(("file", info.st_dev, info.st_ino))
    except AttributeError, OSError, TypeError, ValueError:
        pass
    return result


class IfFoundTextureLayout(NaninovelTextureLayout):
    unity_version = VERSION
    allow_bc7 = True


class IfFoundBc1(IfFoundTextureLayout, NaninovelBc1Texture):
    codec_id = "vn_unity_container:iffound-bc1"
    variant = "iffound-2019-bc1-palette-v1"


class IfFoundBc3(IfFoundTextureLayout, NaninovelBc3Texture):
    codec_id = "vn_unity_container:iffound-bc3"
    variant = "iffound-2019-bc3-palette-v1"


class IfFoundBc7(IfFoundTextureLayout, CorpseFactoryBc7):
    codec_id = "vn_unity_container:iffound-bc7"
    variant = "iffound-2019-bc7-exact-v1"


class IfFoundRaw(IfFoundTextureLayout, NaninovelBlockTexture):
    codec_id = "vn_unity_container:iffound-raw"
    variant = "iffound-2019-raw-empty-stream-v1"
    family = "raw"

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 12) or any(tail):
            fail("variant", "Expected the exact original empty StreamingInfo")


class IfFoundNativeTextures(IfFoundTextureLayout, Unity2019StreamPackage):
    unity_versions = (VERSION,)

    def inline_tail(self, source, offset, count):
        if count != 12:
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


@dataclass(frozen=True)
class Entry:
    group: int
    key: str


@dataclass(frozen=True)
class State:
    groups: tuple
    files: tuple
    projection: bytes
    text_key: str


class IfFoundNativeActors:
    api_version = 2
    codec_id = ID
    version = "1.0.0"
    can_write = True
    batch_read_api_version = 1
    variant = VARIANT
    text_codec = IfFoundControlledEnglish
    config_fields = frozenset(("variant", "groups", "scene_files"))
    supported_locales = frozenset(("en",))

    def __init__(self, check=lambda: None):
        self.check = check
        self.text = self.text_codec()
        self.writer = IfFoundNativeTextures()
        self.serialized = SerializedArchiveCodec()

    def params(self, value):
        try:
            cfg = configuration(value)
        except ValueError as e:
            raise GameAssetError(
                "config", "Invalid If Found native configuration"
            ) from e
        if (
            set(cfg) != self.config_fields
            or cfg["variant"] != self.variant
        ):
            fail("config", "Select the exact native If Found variant")
        groups, scenes = cfg["groups"], cfg["scene_files"]
        if (
            type(groups) is not tuple
            or not 1 <= len(groups) <= 27
            or type(scenes) is not tuple
            or len(scenes) != 26
            or any(type(n) is not str or not SCENE.fullmatch(n) for n in scenes)
            or len(set(scenes)) != 26
        ):
            fail("config", "Select all bounded original If Found speaker scenes")
        names = [SCRIPTS, *scenes]
        for group in groups:
            self.writer.validate_config(group)
            asset = group["asset_file"]
            resources = group["resource_files"]
            if (
                not ASSET.fullmatch(asset)
                or len(resources) > 1
                or any(n != asset + ".resS" for n in resources)
            ):
                fail("config", "Unexpected If Found texture group")
            names.extend((asset, *resources))
        if MAIN not in names or len(names) > 100 or len(set(names)) != len(names):
            fail("config", "If Found native files collide or omit English text")
        return groups, scenes, frozenset(names)

    def validate_config(self, config):
        self.params(config)

    def validate_context(self, config, *, context):
        self.params(config)
        if type(context) is not NativePackageContext or context.source_locale not in self.supported_locales:
            fail("context", "Select an admitted native If Found game slot")

    def text_config(self, locale):
        return TEXT_CONFIG

    @staticmethod
    def sources_for(sources, group):
        return {n: sources[n] for n in (group["asset_file"], *group["resource_files"])}

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        groups, scenes, names = self.params(config)
        try:
            sources = mapping(sources, 100)
        except ValueError as e:
            raise GameAssetError(
                "sources", "Invalid native If Found source mapping"
            ) from e
        if set(sources) != names:
            fail("sources", "Select the exact If Found asset and scene set")
        facts = {n: self.writer.witness(stream) for n, stream in sources.items()}
        locale = context.source_locale
        try:
            verify_scripts(sources[SCRIPTS])
            links = defaultdict(set)
            for scene in scenes:
                self.check()
                for key, values in scene_links(sources[scene], self.check).items():
                    links[key].update(values)
            main = self.serialized.inspect(sources[MAIN], SERIALIZED)
            native = next(
                m
                for m in main.members
                if m.state.path_id == LOCALE_SLOTS[locale] and m.state.class_id == 114
            )
            body = BytesIO()
            self.serialized.read_member(
                sources[MAIN], main, native.key, body, SERIALIZED
            )
            labels = {i: next(iter(v)) for i, v in links.items() if len(v) == 1}
            text = projection(body.getvalue(), labels)
            self.text.parse(text, self.text_config(locale))
        except (ValueError, StopIteration, FormatError) as e:
            raise GameAssetError(
                "layout",
                "Native If Found locale or speaker facts could not be verified",
            ) from e
        leaves = []
        members = [
            ArchiveMember("dialogue", f"dialogue/{locale}.loca", len(text), Entry(-1, ""))
        ]
        for ordinal, group in enumerate(groups):
            self.check()
            leaf = self.writer.inspect(
                self.sources_for(sources, group), group, context=context
            )
            leaves.append(leaf)
            members.extend(
                ArchiveMember(
                    f"g{ordinal:02d}-{m.key}",
                    f"g{ordinal:02d}/{m.name}",
                    m.size,
                    Entry(ordinal, m.key),
                )
                for m in leaf.members
            )
        if any(
            self.writer.witness(stream) != facts[n] for n, stream in sources.items()
        ):
            fail("conflict", "Native If Found sources changed during inspection")
        return ArchiveIndex(
            self.codec_id,
            tuple(members),
            State(tuple(leaves), tuple(sorted(facts.items())), text, native.key),
        )

    def checked(self, sources, index, config, context):
        fresh = self.snapshot(sources, config, context)
        if (
            type(index) is not ArchiveIndex
            or fresh != index
            or fresh.state != index.state
        ):
            fail("conflict", "Native If Found snapshot changed")
        return fresh

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def opened(_):
            yield output

        self.read_members(sources, index, (key,), opened, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        try:
            sources = mapping(sources, 100)
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError(
                "mapping", "Invalid If Found native read inputs"
            ) from error
        fresh = self.checked(sources, index, config, context)
        groups, _, _ = self.params(config)
        if (
            type(keys) is not tuple
            or len(keys) > len(fresh.members)
            or any(type(k) is not str for k in keys)
            or len(set(keys)) != len(keys)
            or not callable(open_output)
        ):
            fail("key", "Expected known native If Found members")
        destinations = []
        source_ids = set().union(*(stream_identities(s) for s in sources.values()))
        destination_ids = set()

        @contextmanager
        def safe_output(key):
            with open_output(key) as output:
                identities = stream_identities(output)
                if identities & source_ids:
                    fail("stream", "If Found output aliases an original")
                if identities & destination_ids:
                    fail("stream", "If Found member destinations must be independent")
                destinations.append(output)
                destination_ids.update(identities)
                yield output

        batches = defaultdict(list)
        for key in keys:
            member = fresh.member(key)
            entry = member.state
            if entry.group < 0:
                with safe_output(key) as output:
                    _write(output, fresh.state.projection)
            else:
                batches[entry.group].append((key, entry.key))
        for group_number, rows in batches.items():
            group = groups[group_number]
            reverse = {native: public for public, native in rows}
            self.writer.read_members(
                self.sources_for(sources, group),
                fresh.state.groups[group_number],
                tuple(reverse),
                lambda key: safe_output(reverse[key]),
                group,
                context=context,
            )
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            sources = mapping(sources, 100)
            config = configuration(config)
            replacements = mapping(replacements)
            outputs = mapping(outputs, 100)
        except ValueError as e:
            raise GameAssetError(
                "mapping", "Invalid If Found native export mapping"
            ) from e
        fresh = self.checked(sources, index, config, context)
        groups, scenes, names = self.params(config)
        if set(outputs) != names or len(replacements) > len(fresh.members):
            fail("sources", "If Found export requires all original native files")
        output_values = tuple(outputs.values())
        if any(
            _aliases(out, source)
            for out in output_values
            for source in sources.values()
        ) or any(
            _aliases(a, b)
            for i, a in enumerate(output_values)
            for b in output_values[i + 1 :]
        ):
            fail("stream", "If Found destinations must be independent")
        if any(_size(out) for out in output_values):
            fail("stream", "If Found export requires empty destinations")
        changes = defaultdict(dict)
        new_text = None
        for key, stream in replacements.items():
            if any(_aliases(stream, f) for f in (*sources.values(), *output_values)):
                fail("stream", "If Found replacement aliases a native stream")
            member = fresh.member(key)
            entry = member.state
            if entry.group < 0:
                if _size(stream) > 5 * 1024**2:
                    fail("limit", "If Found English replacement is too large")
                raw = self.serialized.read(stream, 0, _size(stream))
                text_config = self.text_config(context.source_locale)
                before = self.text.parse(fresh.state.projection, text_config)
                after = self.text.parse(raw, text_config)
                edits = {
                    a.key: b.source
                    for a, b in zip(before.units, after.units, strict=True)
                    if a.source != b.source
                }
                if self.text.render(before, edits, text_config) != raw:
                    fail(
                        "layout",
                        "If Found replacement changed protected actor or native fields",
                    )
                new_text = split(raw)[0]
            else:
                changes[entry.group][entry.key] = stream
        with ExitStack() as stack:
            prepared = {}
            for ordinal, group in enumerate(groups):
                native = self.sources_for(sources, group)
                temp = {
                    n: stack.enter_context(tempfile.TemporaryFile()) for n in native
                }
                self.writer.rebuild(
                    native,
                    fresh.state.groups[ordinal],
                    changes[ordinal],
                    temp,
                    group,
                    context=context,
                )
                if group["asset_file"] == MAIN and new_text is not None:
                    current = temp[MAIN]
                    native_index = self.serialized.inspect(current, SERIALIZED)
                    replacement = stack.enter_context(tempfile.TemporaryFile())
                    self.serialized.rebuild(
                        current,
                        native_index,
                        {fresh.state.text_key: BytesIO(new_text)},
                        replacement,
                        SERIALIZED,
                    )
                    temp[MAIN] = replacement
                prepared.update(temp)
            self.checked(sources, index, config, context)
            for name, out in outputs.items():
                self.check()
                native = prepared.get(name, sources[name])
                for block in self.serialized.blocks(native, 0, _size(native)):
                    _write(out, block)
            self.checked(sources, index, config, context)


class IfFoundNativeActorLocales(IfFoundNativeActors):
    codec_id = LOCALIZED_ID
    variant = LOCALIZED_VARIANT
    text_codec = IfFoundControlledLocales
    supported_locales = frozenset(LOCALE_SLOTS)

    def text_config(self, locale):
        return {"variant": LOCALIZED_TEXT, "locale": locale}
