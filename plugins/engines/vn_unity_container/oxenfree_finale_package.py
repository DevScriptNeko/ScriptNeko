# SPDX-License-Identifier: GPL-3.0-only
"""Locale-gated package for the pinned OXENFREE finale scene source."""
from dataclasses import dataclass
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .oxenfree_contextual import DESKTOP, single
from .oxenfree_finale_fallback import CONFIG as TEXT_CONFIG, MEMBER, SOURCE, OxenfreeFinaleFallback
from .oxenfree_large import SERIAL_CONFIG
from .serialized import SerializedArchiveCodec
from .snapshot import same


PACKAGE_ID = "vn_unity_container:oxenfree-finale-package"
CONFIG = {"variant": "oxenfree-unity6-finale-scene-v1"}


@dataclass(frozen=True)
class Snapshot:
    native: ArchiveIndex
    locales: tuple[str, str]


class OxenfreeFinalePackage:
    api_version, version, codec_id, can_write = 2, "1.0.0", PACKAGE_ID, True

    def __init__(self, cancellation=None):
        self.serialized = SerializedArchiveCodec(cancellation)
        self.text = OxenfreeFinaleFallback()

    @staticmethod
    def validate_config(config):
        try:
            if dict(configuration(config)) == CONFIG:
                return
        except (TypeError, ValueError):
            pass
        raise GameAssetError("config", "Select the exact OXENFREE finale scene package")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in DESKTOP:
            raise GameAssetError("context", "Select an OXENFREE desktop source language")

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        sources = single(sources)
        if set(sources) != {SOURCE}:
            raise GameAssetError("sources", "Expected the exact OXENFREE finale scene path")
        stream = sources[SOURCE]
        native = self.serialized.inspect(stream, SERIAL_CONFIG)
        members = tuple(row for row in native.members if row.name == MEMBER)
        if len(members) != 1 or not 2200 <= members[0].size <= 32000:
            raise GameAssetError("variant", "Expected the bounded OXENFREE finale camera")
        if context.source_locale == "en":
            self.parse(self.native_member(stream, native, members[0].key))
        else:
            members = ()
        return ArchiveIndex(self.codec_id, members, Snapshot(native, (context.source_locale, context.target_locale)))

    def native_member(self, stream, native, key):
        result = BytesIO()
        self.serialized.read_member(stream, native, key, result, SERIAL_CONFIG)
        return result.getvalue()

    def parse(self, content):
        try:
            return self.text.parse(content, TEXT_CONFIG)
        except FormatError as error:
            raise GameAssetError("variant", "Invalid OXENFREE finale camera") from error

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if type(index) is not ArchiveIndex or not same(index, fresh):
            raise GameAssetError("index", "The OXENFREE finale source or locale changed")
        return fresh

    def read_member(self, sources, index, key, output, config, *, context):
        sources = single(sources)
        fresh = self.checked(sources, index, config, context)
        member = fresh.member(key)
        if _size(output) or _aliases(output, sources[SOURCE]):
            raise GameAssetError("streams", "Use an independent empty OXENFREE finale output")
        raw = self.native_member(sources[SOURCE], fresh.state.native, member.key)
        self.parse(raw)
        _write(output, raw)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        sources, outputs = single(sources), single(outputs)
        fresh = self.checked(sources, index, config, context)
        try:
            incoming = mapping(replacements, 1)
        except ValueError as error:
            raise GameAssetError("mapping", "Invalid OXENFREE finale replacement map") from error
        if set(outputs) != {SOURCE}:
            raise GameAssetError("sources", "Expected the exact OXENFREE finale destination")
        source, output = sources[SOURCE], outputs[SOURCE]
        streams = [source, output, *incoming.values()]
        if _size(output) or any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i+1:]):
            raise GameAssetError("streams", "Use independent streams and an empty OXENFREE finale destination")
        checked_replacements = {}
        for key, incoming_stream in incoming.items():
            member = fresh.member(key)
            size = _size(incoming_stream)
            if not 2200 <= size <= 32000:
                raise GameAssetError("limit", "Edited OXENFREE finale camera exceeds its byte budget")
            updated = self.serialized.read(incoming_stream, 0, size)
            if _size(incoming_stream) != size or self.serialized.read(incoming_stream, 0, size) != updated:
                raise GameAssetError("conflict", "OXENFREE finale replacement changed while being read")
            old = self.parse(self.native_member(source, fresh.state.native, member.key))
            new = self.parse(updated)
            targets = {row.key: row.source for row in new.units}
            try:
                if self.text.render(old, targets, TEXT_CONFIG) != updated:
                    raise FormatError("snapshot", "The replacement changed protected native fields")
            except FormatError as error:
                raise GameAssetError("metadata", "Retain native OXENFREE finale fields and controls") from error
            checked_replacements[key] = BytesIO(updated)
        self.checked(sources, index, config, context)
        self.serialized.rebuild(source, fresh.state.native, checked_replacements, output, SERIAL_CONFIG)
        self.checked(sources, index, config, context)
