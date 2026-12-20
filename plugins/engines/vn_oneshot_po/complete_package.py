# SPDX-License-Identifier: GPL-3.0-only
"""Edition-bound PO slot with inert native event/portrait context."""

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
from pathlib import PurePosixPath
import re
import threading

from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    Cancellation,
    FormatError,
    GameAssetError,
    NativePackageContext,
    native_context_to_dict,
)
from . import complete_text as text
from . import marshal_data as marshal
from .pair import EnglishSlot, mapping

CID = "vn_oneshot_po:complete-english-slot"
VARIANT = "oneshot-qualified-native-context-english-slot-v1"
MEMBER = "scriptneko-complete-english-view.json"
PINNED = {
    "oneshot.exe": "20fb75156666d3c8df91d949c271d080367abbb7b20f9687c47985b70a9bb616",
    "x64-vcruntime140-ruby250.dll": "2ca8a573a9795c63fe297c3b2b179d47d322ddcc4d67831bf73caf21a592d8d2",
    "Data/xScripts.rxdata": "1e3e3badb643f81f72c5e8ca3484ea773121653b1e616d12c9570afd3fbdfd58",
}
DATA_NAMES = "8db2ead7b846fe5c025072ef2e9e13ba5d94e612aa9aa437dd162893d1751d0e"
FACE_NAMES = "c02b953babdfb1ef38c525957d4ca9084e282dfd786bf9bc41508b148f0bb41c"
META = {
    "",
    "es",
    "en",
    "POT_VERSION",
    "NAME_SWEARS",
    "NAME_NIKOS",
    "NAMES_LIKE_NIKO",
    "NAMES_LIKE_MOMDAD",
    "NAMES_GROSS",
}
CAP = 64 * 1024**2
CACHE_CAP = 32 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def name_hash(names):
    return sha256(
        json.dumps(list(names), ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def config_names(config):
    frozen = mapping(config, 3)
    if (
        set(frozen) != {"variant", "data_files", "face_files"}
        or frozen["variant"] != VARIANT
    ):
        fail("config", "Select the exact qualified OneShot native context")
    result = []
    for field, count, digest, prefix, suffix in [
        ("data_files", 279, DATA_NAMES, "Data/", ".rxdata"),
        ("face_files", 205, FACE_NAMES, "Graphics/Faces/", ".png"),
    ]:
        values = frozen[field]
        if type(values) not in (list, tuple) or len(values) != count:
            fail("config", "Native context file inventory changed")
        values = tuple(values)
        for value in values:
            if (
                type(value) is not str
                or len(value) > 200
                or not value.startswith(prefix)
                or not value.endswith(suffix)
                or "\\" in value
                or any(p in ("", ".", "..") for p in value.split("/"))
                or str(PurePosixPath(value)) != value
            ):
                fail("config", "Native context needs portable qualified paths")
        if (
            values != tuple(sorted(values))
            or len({v.casefold() for v in values}) != count
            or name_hash(values) != digest
        ):
            fail("config", "Native context filename fingerprint changed")
        result.append(values)
    return result[0], result[1]


def portrait(marker, faces):
    if not marker or marker.casefold() in {"ed", "desktop", "credits"}:
        return None
    return faces.get(marker.casefold())


def project(raw, data_names, face_names, cancellation):
    source = text.parse_po(raw["Languages/es.po"])
    english = text.parse_po(raw["Languages/en.po"])
    faces = {}
    for name in face_names:
        marker = PurePosixPath(name).stem
        if marker.casefold() in faces:
            fail("portrait", "Ambiguous physical portrait identifier")
        faces[marker.casefold()] = marker
    candidates = {}

    def admit(value):
        if value in META or not value:
            return
        key = text.key_for(value)
        if key in candidates and candidates[key] != value:
            fail("collision", "Conflicting native CRC translation key")
        prefix, body, suffix = text.split_text(value)
        if not body or not text.editable(body):
            return
        candidates[key] = value

    for row in source.values():
        if row.referenced or row.source.startswith("@ed "):
            admit(row.source)
    for name in data_names:
        cancellation.check()
        root = marshal.parse(raw[name], cancellation)
        for *_, value in marshal.message_values(root):
            admit(value)
        for *_, value in marshal.database_values(root, PurePosixPath(name).name):
            admit(value)
    rows = []
    for key, full in candidates.items():
        prefix, body, suffix = text.split_text(full)
        native_parts = text.parts(body)
        identifiers = [prefix[1:].split(" ", 1)[0] if prefix.startswith("@") else None]
        identifiers += [token.lstrip("\\")[1:] for _, token in native_parts[:-1]]
        speakers = [portrait(identifier, faces) for identifier in identifiers]
        existing = english.get(key)
        translated = None
        if existing is not None:
            if existing.source != full:
                fail(
                    "collision",
                    "Existing English slot has a conflicting native CRC key",
                )
            translated_full = existing.target
            if (
                not translated_full.startswith(prefix)
                or not translated_full.endswith(suffix)
                or len(translated_full) < len(prefix) + len(suffix)
            ):
                fail("identity", "Existing English slot changed transport metadata")
            translated = translated_full[
                len(prefix) : len(translated_full) - len(suffix) if suffix else None
            ]
        rows.append([f"{key:08x}", prefix, body, suffix, speakers, translated])
    result = text.encode(rows)
    text.CompleteEnglishProjection(cancellation).parse(result, text.CONFIG)
    return result


@dataclass(frozen=True)
class Snapshot:
    names: tuple
    sizes: tuple
    hashes: tuple
    locales: tuple
    view_size: int
    view_hash: bytes


def equal(left, right):
    return text.same(left, right)


class CompleteEnglishSlot:
    api_version = 2
    batch_read_api_version = 1
    codec_id = CID
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.io = EnglishSlot(self.cancellation)
        self.cache = None
        self.active = threading.local()

    @staticmethod
    def validate_config(config):
        config_names(config)

    def validate_context(self, config, *, context):
        config_names(config)
        if type(context) is not NativePackageContext:
            fail("context", "Native OneShot package requires its language context")
        locales = native_context_to_dict(context)
        if locales["source_locale"] != "en":
            fail("context", "The qualified native OneShot source is English")

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        data, faces = config_names(config)
        names = tuple(
            sorted(
                set(
                    data
                    + faces
                    + tuple(PINNED)
                    + (
                        "Languages/es.po",
                        "Languages/en.po",
                        "Languages/language_fonts.ini",
                    )
                )
            )
        )
        streams = mapping(sources, len(names))
        if set(streams) != set(names):
            fail("sources", "Provide every native context file and portrait")
        self.distinct(streams.values())
        return streams, names, data, faces

    @staticmethod
    def distinct(streams):
        identities, objects = set(), set()
        for stream in streams:
            if id(stream) in objects:
                fail("stream", "Native package streams must be distinct")
            objects.add(id(stream))
            try:
                stat = os.fstat(stream.fileno())
            except AttributeError, io.UnsupportedOperation:
                continue
            except (OSError, ValueError, TypeError) as error:
                raise GameAssetError(
                    "stream", "Cannot inspect stream identity"
                ) from error
            identity = (stat.st_dev, stat.st_ino)
            if not stat.st_ino or identity in identities:
                fail("stream", "Native package file identities must be distinct")
            identities.add(identity)

    def capture(self, streams, names):
        raw, total = {}, 0
        for name in names:
            self.cancellation.check()
            value = self.io.read(streams[name], 16 * 1024**2)
            total += len(value)
            if not value or total > CAP:
                fail("limit", "Native context exceeds its aggregate byte budget")
            raw[name] = value
        for name, digest in PINNED.items():
            if sha256(raw[name]).hexdigest() != digest:
                fail("source_fingerprint", "Native OneShot loader edition changed")
        fonts = (
            raw["Languages/language_fonts.ini"].decode("utf8", "strict").splitlines()
        )
        if sum(bool(re.match(r"^en\s*=", line)) for line in fonts) != 1:
            fail("fontmap", "Qualified English font mapping is missing or ambiguous")
        return raw

    def fresh(self, sources, config, context):
        streams, names, data, faces = self.inputs(sources, config, context)
        context_dict = native_context_to_dict(context)
        locales = (context_dict["source_locale"], context_dict["target_locale"])
        raw = self.capture(streams, names)
        hashes = tuple(sha256(raw[n]).digest() for n in names)
        cache_key = (names, hashes, locales, data, faces)
        if self.cache is not None and self.cache[0] == cache_key:
            view = self.cache[1]
        else:
            try:
                view = project(raw, data, faces, self.cancellation)
            except (FormatError, marshal.MarshalError) as error:
                raise GameAssetError(
                    "format", "Native OneShot data cannot be projected safely"
                ) from error
            weight = (
                len(view)
                + sum(len(n.encode()) + 128 for n in names)
                + len(hashes) * 64
                + 4096
            )
            self.cache = (cache_key, view) if weight <= CACHE_CAP else None
        state = Snapshot(
            names,
            tuple(len(raw[n]) for n in names),
            hashes,
            locales,
            len(view),
            sha256(view).digest(),
        )
        members = (ArchiveMember("view", MEMBER, len(view)),) + tuple(
            ArchiveMember(n, n, len(raw[n])) for n in faces
        )
        index = ArchiveIndex(CID, members, state)
        self.final(streams, raw, index, index, config, context)
        return streams, raw, view, index

    def final(self, streams, raw, index, checked, config, context):
        self.validate_context(config, context=context)
        data, faces = config_names(config)
        if not equal(index, checked):
            fail("index", "Native package snapshot changed")
        if (
            native_context_to_dict(context)["source_locale"],
            native_context_to_dict(context)["target_locale"],
        ) != checked.state.locales:
            fail("context", "Native package language context changed")
        if self.capture(streams, checked.state.names) != raw:
            fail("conflict", "Native package original source changed")
        if not equal(index, checked):
            fail("index", "Native package snapshot changed during source verification")

    def inspect(self, sources, config, *, context):
        return self.fresh(sources, config, context)[3]

    def checked(self, sources, index, config, context):
        streams, raw, view, fresh = self.fresh(sources, config, context)
        if not equal(index, fresh):
            fail("conflict", "Native package source, context or index changed")
        return streams, raw, view, fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        def opened(key):
            return nullcontext(output)

        self.read_members(
            sources, index, (member_key,), opened, config, context=context
        )

    def read_members(self, sources, index, member_keys, opened, config, *, context):
        if getattr(self.active, "batch", False):
            fail("batch", "Native package callbacks cannot re-enter their batch")
        self.active.batch = True
        try:
            streams, raw, view, fresh = self.checked(sources, index, config, context)
            if (
                type(member_keys) not in (tuple, list)
                or len(member_keys) > len(fresh.members)
                or not callable(opened)
            ):
                fail(
                    "batch",
                    "Native batch requires bounded ordered keys and an output factory",
                )
            keys = tuple(member_keys)
            if (
                any(type(k) is not str for k in keys)
                or len(keys) > len(fresh.members)
                or len(set(keys)) != len(keys)
                or any(k not in {m.key for m in fresh.members} for k in keys)
            ):
                fail("member", "Invalid native package batch selection")
            outputs, output_files = [], set()
            for key in keys:
                self.cancellation.check()
                with opened(key) as output:
                    self.distinct([*streams.values(), output])
                    if any(output is previous for previous in outputs):
                        fail("stream", "Native batch outputs must be distinct")
                    outputs.append(output)
                    try:
                        stat = os.fstat(output.fileno())
                    except AttributeError, io.UnsupportedOperation:
                        pass
                    except (OSError, ValueError, TypeError) as error:
                        raise GameAssetError(
                            "stream", "Cannot inspect native batch output"
                        ) from error
                    else:
                        identity = (stat.st_dev, stat.st_ino)
                        if not stat.st_ino or identity in output_files:
                            fail("stream", "Native batch output file was reused")
                        output_files.add(identity)
                    if not equal(index, fresh):
                        fail("index", "Native package snapshot changed in callback")
                    self.io.write(output, view if key == "view" else raw[key])
            self.final(streams, raw, index, fresh, config, context)
        finally:
            self.active.batch = False

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, raw, view, fresh = self.checked(sources, index, config, context)
        changes = mapping(replacements, len(fresh.members))
        outputs = mapping(outputs, len(raw))
        if set(outputs) != set(raw) or set(changes) - {m.key for m in fresh.members}:
            fail("member", "Invalid native package replacements or outputs")
        self.distinct([*streams.values(), *outputs.values(), *changes.values()])
        for output in outputs.values():
            self.io.empty(output)
        result = dict(raw)
        for key, replacement in changes.items():
            candidate = self.io.read(replacement, text.MAX_VIEW)
            if self.io.read(replacement, text.MAX_VIEW) != candidate:
                fail("conflict", "Native package replacement changed")
            if key != "view":
                from scriptneko.sdk import RasterImageCodec

                codec = RasterImageCodec("resource_loose_raster:raster")
                original = codec.decode(raw[key], {"format": "png"})
                after_image = codec.decode(candidate, {"format": "png"})
                if [(f.frame_id, f.width, f.height) for f in original.frames] != [
                    (f.frame_id, f.width, f.height) for f in after_image.frames
                ]:
                    fail("image", "Native portrait geometry changed")
                rebuilt = codec.encode(
                    original,
                    {f.frame_id: f.png for f in after_image.frames},
                    {"format": "png"},
                )
                if rebuilt != candidate:
                    fail("image", "Native portrait opaque metadata changed")
                result[key] = candidate
                continue
            adapter = text.CompleteEnglishProjection(self.cancellation)
            before = adapter.parse(view, text.CONFIG)
            after = adapter.parse(candidate, text.CONFIG)
            if len(before.units) != len(after.units):
                fail("identity", "Native English source unit count changed")
            diff = {
                b.key: b.target
                for a, b in zip(before.units, after.units)
                if a.target != b.target
            }
            if adapter.render(before, diff, text.CONFIG) != candidate:
                fail(
                    "identity",
                    "Native English source, portraits or hidden metadata changed",
                )
            english = text.parse_po(raw["Languages/en.po"])
            patches = []
            appended = []
            for old, new in zip(before.state.rows, after.state.rows, strict=True):
                if old[-1] == new[-1]:
                    continue
                key, prefix, body, suffix, speakers, translated = new
                if translated is None:
                    fail("identity", "Native English row cannot be removed")
                full = prefix + body + suffix
                value = prefix + translated + suffix
                existing = english.get(int(key, 16))
                if existing is not None:
                    patches.append((*existing.target_span, text.quote(value)))
                else:
                    appended.append(
                        b"\nmsgid "
                        + text.quote(full)
                        + b"\nmsgstr "
                        + text.quote(value)
                        + b"\n"
                    )
            native = raw["Languages/en.po"]
            for start, end, value in sorted(patches, reverse=True):
                native = native[:start] + value + native[end:]
            result["Languages/en.po"] = native + b"".join(appended)
            if project(result, *config_names(config), self.cancellation) != candidate:
                fail(
                    "integrity",
                    "Native English output does not reproduce the requested view",
                )
        self.final(streams, raw, index, fresh, config, context)
        for name in fresh.state.names:
            self.io.write(outputs[name], result[name])
        self.final(streams, raw, index, fresh, config, context)
