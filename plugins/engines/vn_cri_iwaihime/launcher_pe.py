# SPDX-License-Identifier: GPL-3.0-only
"""Exact bounded PE resource slots for Iwaihime's unsigned Windows launcher."""

from collections.abc import Mapping
from hashlib import sha256
from struct import pack_into, unpack_from, error as StructError

from scriptneko.sdk import (
    ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, ImageDocument, ImageFrame, Unit,
    decode_png_rgba, encode_rgba_png,
)
from . import cpk
from .launcher_resource_layout import dialog, string_block


ARCHIVE = "vn_cri_iwaihime:launcher-resources"
FORMAT = "vn_cri_iwaihime:launcher-windows-text"
IMAGE = "vn_cri_iwaihime:launcher-windows-icon"
ARCHIVE_CONFIG = {"variant": "iwaihime-steam-exact-pe-resources-v1"}
ICON_CONFIG = {"variant": "iwaihime-steam-bgra-32-bit-icon-v1"}
LENGTH = 18_934_784
IMMUTABLE_HASH = "d811e79d297b6223ae0f6e16c7b5bd812cf8c0a50e514c31c9b23a18f1479196"
SLOTS = {
    "icon-01.dib": (0x117BE28, 270_376, 0x11B09C),
    "icon-02.dib": (0x11BDE68, 270_376, 0x11B0AC),
    "dialog-language.res": (0x11FFFD8, 342, 0x11B0BC),
    "dialog-103.res": (0x11FFEB8, 288, 0x11B0CC),
    "strings-07.res": (0x1200130, 40, 0x11B0DC),
    "strings-19.res": (0x1200158, 56, 0x11B0EC),
    "strings-20.res": (0x1200190, 36, 0x11B0FC),
    "strings-26.res": (0x12001B8, 104, 0x11B10C),
}
WINDOW, SIDE, END = 40, 256, 40 + 256 * 256 * 4


def require(condition, message, code="variant"):
    if not condition:
        raise GameAssetError(code, message)


def payload(data):
    require(len(data) == 270_376 and unpack_from("<IiiHHIIiiII", data) == (40, 256, 512, 1, 32, 0, 270336, 0, 0, 0, 0),
            "The launcher icon must retain its original DIB shape")
    return data[WINDOW:END]


def text_fields(raw, name, updates=()):
    limit = SLOTS[name][1]
    codec = dialog if name.startswith("dialog-") else string_block
    if not 0 < len(raw) <= limit:
        raise FormatError("variant", "The launcher text resource exceeded its original size")
    try:
        return codec(raw, updates)
    except (ValueError, StructError, KeyError) as exc:
        raise FormatError("variant", "The launcher text resource layout changed") from exc


def inventory(raw):
    require(len(raw) == LENGTH, "Unknown Iwaihime launcher extent")
    immutable = bytearray(raw)
    entries = {}
    for key, (offset, limit, position) in SLOTS.items():
        size, = unpack_from("<I", raw, position)
        require(0 < size <= limit and not any(raw[offset + size:offset + limit]),
                "The launcher resource exceeded its original slot or padding changed")
        entries[key] = raw[offset:offset + size]
        immutable[offset:offset + limit] = bytes(limit)
        immutable[position:position + 4] = bytes(4)
    require(sha256(immutable).hexdigest() == IMMUTABLE_HASH, "The executable no longer matches the required nonresource bytes")
    for key, resource in entries.items():
        if key.endswith(".dib"):
            payload(resource)
        else:
            text_fields(resource, key)
    return entries


class LauncherResources:
    api_version, version, can_write, codec_id = 1, "1.0.0", True, ARCHIVE

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == ARCHIVE_CONFIG, "Select the exact Iwaihime launcher", "config")

    def inspect(self, source, config):
        self.validate_config(config)
        require(cpk.size(source) == LENGTH, "Unexpected Iwaihime launcher size")
        raw = cpk.read(source, 0, LENGTH)
        entries = inventory(raw)
        members = tuple(ArchiveMember(name, f"launcher/{name}", len(data)) for name, data in entries.items())
        return ArchiveIndex(self.codec_id, members, sha256(raw).digest())

    def read_member(self, source, index, member_key, output, config):
        require(source is not output and index == self.inspect(source, config), "Unexpected launcher snapshot", "conflict")
        member = index.member(member_key)
        start, _, _ = SLOTS[member.key]
        cpk.write(output, cpk.read(source, start, member.size))

    def rebuild(self, source, index, replacements, output, config):
        require(source is not output and index == self.inspect(source, config), "Unexpected launcher snapshot", "conflict")
        require(replacements.keys() <= SLOTS.keys(), "Unknown launcher resource", "key")
        raw = bytearray(cpk.read(source, 0, LENGTH))
        for name, replacement in replacements.items():
            offset, limit, position = SLOTS[name]
            size = cpk.size(replacement)
            require(0 < size <= limit, "The translated launcher text does not fit its original resource slot", "limit")
            edited = cpk.read(replacement, 0, size)
            original = raw[offset:offset + index.member(name).size]
            if name.endswith(".dib"):
                payload(edited)
                require(edited[:WINDOW] == original[:WINDOW] and edited[WINDOW+3:END:4] == original[WINDOW+3:END:4]
                        and edited[END:] == original[END:], "Keep the launcher icon transparency and native mask", "metadata")
            else:
                old, _ = text_fields(original, name)
                new, _ = text_fields(edited, name)
                canonical = text_fields(original, name, new.items())[1]
                require(old.keys() == new.keys() and canonical == edited, "Launcher edits may change UI text cells only", "metadata")
            raw[offset:offset + limit] = edited.ljust(limit, b"\0")
            pack_into("<I", raw, position, size)
        inventory(bytes(raw))
        for offset in range(0, len(raw), cpk.CHUNK):
            cpk.write(output, bytes(raw[offset:offset + cpk.CHUNK]))


class LauncherText:
    api_version, version, can_write, format_id = 1, "1.0.0", True, FORMAT

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"member"} or type(config["member"]) is not str
                or config["member"] not in SLOTS or not config["member"].endswith(".res")):
            raise FormatError("config", "Select a qualified Iwaihime launcher text resource")

    def parse(self, raw, config):
        self.validate_config(config)
        values, exact = text_fields(raw, config["member"])
        if exact != raw:
            raise FormatError("variant", "Noncanonical launcher resource layout")
        units = tuple(Unit(key=str(key), source=value, order=order) for order, (key, value) in enumerate(values.items()))
        return Document(FORMAT, raw, units, None)

    def render(self, document, translations, config):
        name = config["member"]
        baseline = self.parse(document.raw, config)
        keys, _ = text_fields(document.raw, name)
        if not isinstance(translations, Mapping) or baseline != document or translations.keys() - {str(key) for key in keys}:
            raise FormatError("conflict", "Unexpected Iwaihime launcher text snapshot")
        if any(type(text) is not str or not text or len(text) > 256 or "\0" in text for text in translations.values()):
            raise FormatError("encoding", "Launcher text must remain a nonempty bounded Unicode string")
        targets = {key: translations[str(key)] for key in keys if str(key) in translations}
        _, output = text_fields(document.raw, name, targets.items())
        if len(output) > SLOTS[name][1]:
            raise FormatError("limit", "The launcher translation exceeds the available native resource bytes")
        actual = self.parse(output, config)
        if tuple(unit.source for unit in actual.units) != tuple(translations.get(unit.key, unit.source) for unit in document.units):
            raise FormatError("verification", "Launcher text failed a fresh native read")
        return output


def convert(raw):
    lanes = bytearray(raw)
    lanes[0::4], lanes[2::4] = raw[2::4], raw[0::4]
    width = SIDE * 4
    return b"".join(lanes[at:at + width] for at in range(len(raw) - width, -1, -width))


class LauncherIcon:
    api_version, version, can_write, codec_id = 1, "1.0.0", True, IMAGE

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == ICON_CONFIG, "Select the precise Iwaihime icon shape", "config")

    def decode(self, raw, config):
        self.validate_config(config)
        pixels = convert(payload(raw))
        return ImageDocument(self.codec_id, raw, (ImageFrame("icon", encode_rgba_png(SIDE, SIDE, pixels), SIDE, SIDE),))

    def encode(self, document, replacements, config):
        require(isinstance(replacements, Mapping) and document == self.decode(document.raw, config)
                and replacements.keys() <= {"icon"}, "Unexpected Iwaihime icon snapshot", "conflict")
        if not replacements:
            return document.raw
        width, height, rgba = decode_png_rgba(replacements["icon"])
        pixels = convert(rgba)
        old = payload(document.raw)
        require((width, height) == (SIDE, SIDE) and pixels[3::4] == old[3::4],
                "Keep the exact icon geometry and transparency", "geometry")
        return document.raw[:WINDOW] + pixels + document.raw[END:]
