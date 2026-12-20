# SPDX-License-Identifier: GPL-3.0-only
"""Root Double 1035581. Additional display channels and shared text pointers."""

from collections.abc import Mapping
from dataclasses import replace
from struct import pack_into, unpack_from

from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    Document,
    FormatError,
    GameAssetError,
    Unit,
)
from . import voice86 as v
from .display_layouts import LAYOUTS

sn = v.sn
base = v.base
PROFILE = (
    "profile_root_double_native:windows-steam-438130-en-display-channels-and-static-art",
    "1.6.0",
)
TEXT = "vn_yeti_regista_voice86:root-double-display-text"
ARCHIVE = "vn_yeti_regista_voice86:root-double-display-sn"
CONFIG = {"variant": "root-double-1035581-display-v1"}
COUNTS = (65691, 36847)


def ptr(s, ref):
    return unpack_from("<I", s, ref)[0]


def native(s, pos, lower):
    end = sn.string_boundary(s, pos, lower)
    text = s[pos:end].decode("cp932")
    sn.require(
        text.isprintable() and text.strip() and text.encode("cp932") == s[pos:end],
        "invalid additional text",
    )
    return text


def identify(s):
    # All edits append data in whole LZSS windows. The final 256 original
    # bytes in each of these 87 scenes lie in the immutable stock string pool.
    sn.require(type(s) is bytes and 4 <= len(s) <= sn.MAX_MEMBER, "scene")
    for plan in LAYOUTS.get(len(s) % base.sn_compact.WINDOW, ()):
        length, tail = plan[:2]
        if len(s) >= length and sn.digest(s[length - 256 : length]) == tail:
            return plan
    return None


def fingerprint(scene, length, refs):
    masked = bytearray(scene[:length])
    for r in refs:
        sn.require(0 < r <= length - 260, "invalid text address")
        masked[r : r + 4] = bytes(4)
    return sn.digest(masked)


def project(s):
    plan = identify(s)
    if plan is None:
        return v.fields(s), {}, {}
    length, _, signature, extras, aliases, labels, rare = plan
    # Three 1.3 rare-record signatures include a 0x85 pointer. Restore
    # just those stock coordinates on a metadata-only copy. The actual
    # pointers must still match the active 0x86 values on the original input.
    probe = bytearray(s)
    for r, p in rare.items():
        pack_into("<I", probe, r, p)
    previous, original_aliases = v.project(bytes(probe))
    items = {f.key: f for f in previous}
    for key, r in aliases.items():
        sn.require(
            key in items and ptr(s, r) == ptr(s, items[key].reference),
            "stale shared address",
        )
    for key, r in extras.items():
        text = native(s, ptr(s, r), r + 4)
        items[key] = base.TextField(key, r, text, None, "cp932", True)
    # Source labels refer to the unchanged original strings, even if a
    # separately editable field containing that name was translated.
    for key, p in labels.items():
        sn.require(
            key in items and not items[key].speaker and p < length,
            "invalid source role",
        )
        items[key] = replace(items[key], speaker=native(s, p, 0))
    refs = (
        [f.reference for f in items.values()]
        + list(original_aliases.values())
        + list(aliases.values())
    )
    sn.require(fingerprint(s, length, refs) == signature, "changed scene structure")
    return tuple(items.values()), aliases, extras


def fields(s):
    return project(s)[0]


def patch(stock, edits):
    items, aliases, extras = project(stock)
    sn.require(
        isinstance(edits, Mapping) and edits.keys() <= {f.key for f in items},
        "unknown field",
    )
    previous = {k: w for k, w in edits.items() if k not in extras}
    data = bytearray(v.patch(stock, previous) if previous else stock)
    for f in items:
        if f.key in aliases:
            r = aliases[f.key]
            data[r : r + 4] = data[f.reference : f.reference + 4]
        if f.key not in extras:
            continue
        w = edits.get(f.key, f.text)
        if w == f.text:
            continue
        sn.require(
            type(w) is str
            and w.isprintable()
            and w.strip()
            and len(w) <= 2000
            and base.old.extra.punctuation(w) == base.old.extra.punctuation(f.text)
            and base.permitted_inline(f.text, w),
            "invalid supplemental characters or controls",
        )
        pack_into("<I", data, f.reference, len(data))
        data.extend(w.encode(f.encoding) + b"\0")
        sn.require(len(data) <= sn.MAX_MEMBER, "scene limit")
    data.extend(bytes((len(stock) - len(data)) % base.sn_compact.WINDOW))
    result = bytes(data)
    sn.require(len(result) <= sn.MAX_MEMBER, "scene limit")
    expected = tuple(replace(f, text=edits.get(f.key, f.text)) for f in items)
    sn.require(fields(result) == expected, "reopened scene differs")
    return result


class DisplayScene:
    api_version = 1
    version = "1.0.0"
    format_id = TEXT

    def validate_config(self, value):
        if not isinstance(value, Mapping) or value != CONFIG:
            raise FormatError("config", "Select Root Double 1035581 display channels")

    def parse(self, raw, value):
        self.validate_config(value)
        try:
            units = tuple(
                Unit(f.key, f.text, speaker=f.speaker, order=i)
                for i, f in enumerate(fields(raw))
            )
            return Document(TEXT, raw, units, sn.digest(raw))
        except ValueError as exc:
            raise FormatError("scene", "Invalid Root Double display channels") from exc

    def render(self, document, translations, value):
        self.validate_config(value)
        if (
            type(document) is not Document
            or document != self.parse(document.raw, value)
            or document.state != sn.digest(document.raw)
        ):
            raise FormatError("snapshot", "Changed scene")
        try:
            return patch(document.raw, translations)
        except ValueError as exc:
            raise FormatError("text", "Invalid Root Double display edit") from exc


class DisplayArchive(v.VoiceArchive):
    codec_id = ARCHIVE

    def validate_config(self, value):
        if not isinstance(value, Mapping) or value != CONFIG:
            raise GameAssetError("config", "Select Root Double 1035581 display archive")

    def inspect(self, source, value):
        self.validate_config(value)
        raw = self.read_stock(source)
        members = []
        total = named = plans = 0
        try:
            group = sn.scenes(sn.lzss.unpack(raw))
            for n, s in enumerate(group[:-1]):
                self.cancellation.check()
                rows, aliases, extras = project(s)
                plans += bool(aliases or extras)
                if rows:
                    total += len(rows)
                    named += sum(bool(f.speaker) for f in rows)
                    members.append(
                        ArchiveMember(f"{n:03d}", f"scenario/{n:03d}.rds", len(s))
                    )
            sn.require(
                len(members) == base.DOCUMENTS
                and plans == 87
                and (total, named) == COUNTS,
                "unexpected display census",
            )
        except ValueError as exc:
            raise GameAssetError(
                "scene", "Invalid Root Double display archive"
            ) from exc
        return ArchiveIndex(
            ARCHIVE, tuple(members), base.ArchiveSnapshot(group, sn.digest(raw))
        )

    def snapshot(self, source, index, value):
        self.validate_config(value)
        raw = self.read_stock(source)
        if (
            type(index) is not ArchiveIndex
            or index.codec_id != ARCHIVE
            or type(index.state) is not base.ArchiveSnapshot
            or index.state.packed_digest != sn.digest(raw)
        ):
            raise GameAssetError("snapshot", "Changed Root Double source")
        return raw, index.state.group

    def rebuild(self, source, index, replacements, output, value):
        raw, original = self.snapshot(source, index, value)
        if index.state.packed_digest != sn.STOCK:
            raise GameAssetError(
                "stock", "Rebuild requires the original 1035581 archive"
            )
        if not isinstance(replacements, Mapping) or replacements.keys() - {
            m.key for m in index.members
        }:
            raise GameAssetError("member", "Unknown display scene")
        revised = list(original)
        try:
            sn.require(
                sn.digest(sn.pack_scenes(original)) == sn.BODY, "changed scene snapshot"
            )
            for key, stream in replacements.items():
                self.cancellation.check()
                size = base.size(stream)
                sn.require(0 < size <= sn.MAX_MEMBER, "invalid scene size")
                candidate = base.read(stream, 0, size)
                n = int(key)
                sn.require(
                    patch(original[n], {f.key: f.text for f in fields(candidate)})
                    == candidate,
                    "noncanonical scene",
                )
                revised[n] = candidate
            result = (
                raw
                if tuple(revised) == original
                else base.sn_repack_policy.build(raw, original, revised)[0]
            )
        except ValueError as exc:
            raise GameAssetError("scene", "Unexpected changes outside text") from exc
        base.write(output, result)
