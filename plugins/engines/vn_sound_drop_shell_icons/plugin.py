# SPDX-License-Identifier: GPL-3.0-only
"""Bounded image resources for the exact Sound of Drop Steam Windows launchers."""

from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


ARCHIVE = "vn_sound_drop_shell_icons:pe-fixed-rgb-resources"
IMAGE = "vn_sound_drop_shell_icons:dib32-fixed-alpha-mask"
VARIANT = "steam-windows-shell-icon-pe-v1"
CARRIERS = {
    "shizuku.exe": (21_504, "2afd3151be2fc114c4e94b85a803d71dcab0b151832cbc0e64560e1ff4a6163e",
                    "c551d2578a9f122cb8b67005c5ff8a64499e4c322190d48d876116d649a3b3e5", {16: 0x4578, 32: 0x34D0}),
    "lib/windows-i686/shizuku.exe": (23_040, "5592e2909805ce7b08404eda80f5a1d55bc27ff152622bfd90baa6e6d5fb7ef1",
                    "38dbb77707d65b19752b27cc2f07a60ebc610ff1fdb523dafcd9706548a02f5e", {16: 0x4BC0, 32: 0x3B18}),
}
DIBS = {
    16: (1_128, "3963115fd1604202331625cc0e81d61f21d517b44665467500935c4eba812d29"),
    32: (4_264, "d73641efe7777d837664f64749521eb481e64e39e83f773127b83d2b17e33595"),
}
HEADER = 40


def require(condition, message, code="variant"):
    if not condition:
        raise GameAssetError(code, message)


def member_name(width):
    return f"shell/icon-{width}.dib"


def dib_pixels(raw, width):
    extent, expected = DIBS[width]
    require(type(raw) is bytes and len(raw) == extent, "Keep the original Sound of Drop DIB extent.")
    require(unpack_from("<IiiHHIIiiII", raw) == (HEADER, width, width * 2, 1, 32, 0, 0, 0, 0, 0, 0),
            "The Sound of Drop icon header changed.")
    end = HEADER + width * width * 4
    protected = raw[:HEADER] + raw[HEADER + 3:end:4] + raw[end:]
    require(sha256(protected).hexdigest() == expected, "Keep the original Sound of Drop icon alpha and mask.", "metadata")
    return raw[HEADER:end]


def convert_pixels(raw, width):
    converted = bytearray(raw)
    converted[0::4], converted[2::4] = raw[2::4], raw[0::4]
    stride = width * 4
    return b"".join(converted[offset:offset + stride] for offset in range(len(raw) - stride, -1, -stride))


def read_exact(stream, size):
    stream.seek(0)
    data = stream.read(size + 1)
    require(type(data) is bytes and len(data) == size, "Unexpected Sound of Drop resource extent.", "limit")
    return data


def inventory(raw, carrier):
    size, _, immutable, offsets = CARRIERS[carrier]
    require(len(raw) == size and raw[:2] == b"MZ", "Unknown Sound of Drop PE executable.")
    normalized = bytearray(raw)
    for width, offset in offsets.items():
        extent, _ = DIBS[width]
        dib_pixels(raw[offset:offset + extent], width)
        start, count = offset + HEADER, width * width
        for channel in range(3):
            normalized[start + channel:start + count * 4:4] = bytes(count)
    require(sha256(normalized).hexdigest() == immutable, "Sound of Drop executable bytes changed outside the icon RGB slots.")
    return offsets


class SoundDropPeIcons:
    api_version, version, can_write, codec_id = 1, "1.0.0", True, ARCHIVE

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and set(config) == {"variant", "carrier"} and config["variant"] == VARIANT
                and type(config["carrier"]) is str and config["carrier"] in CARRIERS,
                "Select one exact Sound of Drop Windows launcher source.", "config")

    def snapshot(self, raw, config):
        offsets = inventory(raw, config["carrier"])
        return ArchiveIndex(self.codec_id, tuple(ArchiveMember(str(width), member_name(width), DIBS[width][0])
                                                for width in offsets), sha256(raw).digest())

    def inspect(self, source, config):
        self.validate_config(config)
        return self.snapshot(read_exact(source, CARRIERS[config["carrier"]][0]), config)

    def read_member(self, source, index, key, output, config):
        self.validate_config(config)
        require(source is not output, "Source and destination must be distinct.", "stream")
        size, _, _, offsets = CARRIERS[config["carrier"]]
        raw = read_exact(source, size)
        require(index == self.snapshot(raw, config), "The Sound of Drop executable snapshot changed.", "snapshot")
        entry = index.member(key)
        offset = offsets[int(entry.key)]
        result = raw[offset:offset + entry.size]
        require(output.write(result) == len(result), "The icon resource output was truncated.", "io")

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        require(source is not output and isinstance(replacements, Mapping) and len(replacements) <= 2,
                "Expected a distinct output and a bounded set of icon replacements.", "stream")
        size, _, _, offsets = CARRIERS[config["carrier"]]
        raw = read_exact(source, size)
        require(index == self.snapshot(raw, config), "The Sound of Drop executable snapshot changed.", "snapshot")
        rebuilt = bytearray(raw)
        for key, replacement in replacements.items():
            require(replacement is not source and replacement is not output, "Replacement streams must be distinct.", "stream")
            member = index.member(key)
            width = int(member.key)
            offset = offsets[width]
            pixels = read_exact(replacement, member.size)
            dib_pixels(pixels, width)
            rebuilt[offset:offset + member.size] = pixels
        result = bytes(rebuilt)
        self.snapshot(result, config)
        require(output.write(result) == len(result), "The PE output was truncated.", "io")


class SoundDropIconDib:
    api_version, version, can_write, codec_id = 1, "1.0.0", True, IMAGE

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and set(config) == {"width"} and type(config["width"]) is int and config["width"] in DIBS,
                "Select a qualified Sound of Drop DIB size.", "config")

    def decode(self, raw, config):
        self.validate_config(config)
        width = config["width"]
        pixels = convert_pixels(dib_pixels(raw, width), width)
        return ImageDocument(self.codec_id, raw, (ImageFrame("icon", encode_rgba_png(width, width, pixels), width, width),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document == self.decode(document.raw, config),
                "The Sound of Drop icon snapshot changed.", "snapshot")
        require(isinstance(replacements, Mapping) and set(replacements) <= {"icon"},
                "Unexpected Sound of Drop icon replacement key.", "conflict")
        if not replacements:
            return document.raw
        width = config["width"]
        png = replacements["icon"]
        require(type(png) is bytes and 24 <= len(png) <= 65_536 and png[:8] == b"\x89PNG\r\n\x1a\n"
                and png[12:16] == b"IHDR" and unpack_from(">II", png, 16) == (width, width),
                "Replacement PNG must have the same icon dimensions.", "geometry")
        actual_width, actual_height, rgba = decode_png_rgba(png)
        require((actual_width, actual_height) == (width, width), "The Sound of Drop icon dimensions changed.", "geometry")
        pixels = convert_pixels(rgba, width)
        result = document.raw[:HEADER] + pixels + document.raw[HEADER + len(pixels):]
        dib_pixels(result, width)
        return result


def setup(context):
    context.register_archive_codec(SoundDropPeIcons())
    context.register_image_codec(SoundDropIconDib())
