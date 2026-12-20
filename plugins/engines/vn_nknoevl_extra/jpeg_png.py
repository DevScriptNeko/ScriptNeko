# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in opaque PNG promotion for the pinned NekoNovel D3DX9 in-memory loader.

Unchanged JPEG bytes remain exact. This is not an extension-renaming codec:
the caller retains the original archive member name, while edited pixels use
native PNG understood by the qualified D3DXCreateTextureFromFileInMemoryEx path.
"""

# Reuses ScriptNeko's own GPL-3.0-only JPEG/metadata promotion implementation.
# The NekoNovel loader qualification and runtime pins are independent.
from collections.abc import Mapping
from io import BytesIO
from types import MappingProxyType
import struct
from PIL import Image, PngImagePlugin
from PIL.TiffImagePlugin import IFDRational
from scriptneko.sdk import (
    GameAssetError,
    ImageDocument,
    RasterImageCodec,
    ImageFrame,
    decode_png_rgba,
)

VARIANT = "nekonovel-d3dx9-40-opaque-jpeg-png-v1"
CONFIG = {"variant": VARIANT}
PNG = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 64 * 1024**2
MAX_METADATA = 1024**2
# The pinned corpus has 32 JPEG buffers with opaque bytes after the first EOI.
# Both full-buffer and exact EOI-prefix pixels were independently compared.
# Keep those bytes inert and exact; do not interpret, discard or execute them.
MAX_OPAQUE_TRAILER = 4 * 1024**2


def fail(message, code="image"):
    raise GameAssetError(code, message)


class BoundedOutput(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_BYTES:
            fail("Promoted PNG exceeds the native byte budget", "limit")
        return super().write(data)


def jpeg_metadata(raw):
    """Collect exact APP/COM segments, including progressive inter-scan metadata."""
    if not raw.startswith(b"\xff\xd8"):
        fail("Expected the original JPEG signature")
    position = 2
    segments = []
    total = 0
    count = 0
    ended = False
    while position < len(raw):
        if raw[position] != 255:
            fail("Invalid JPEG marker boundary", "metadata")
        start = position
        while position < len(raw) and raw[position] == 255:
            position += 1
        if position >= len(raw):
            fail("Truncated JPEG marker", "metadata")
        marker = raw[position]
        position += 1
        count += 1
        if count > 65536:
            fail("JPEG marker count exceeds its bound", "limit")
        if marker == 0xD9:
            trailer = raw[position:]
            if len(trailer) > MAX_OPAQUE_TRAILER:
                fail("JPEG opaque trailer exceeds its preservation budget", "metadata")
            ended = True
            break
        if marker in (0, 0xD8) or 0xD0 <= marker <= 0xD7:
            fail("Unexpected standalone JPEG marker", "metadata")
        if position + 2 > len(raw):
            fail("Truncated JPEG segment", "metadata")
        length = struct.unpack_from(">H", raw, position)[0]
        if length < 2 or position + length > len(raw):
            fail("Invalid JPEG segment size", "metadata")
        end = position + length
        if 0xE0 <= marker <= 0xEF or marker == 0xFE:
            segment = raw[start:end]
            total += len(segment)
            if total > MAX_METADATA:
                fail("JPEG metadata exceeds its preservation budget", "limit")
            segments.append(segment)
        position = end
        if marker == 0xDA:
            while True:
                next_marker = raw.find(b"\xff", position)
                if next_marker < 0:
                    fail("JPEG scan lacks an end marker", "metadata")
                cursor = next_marker + 1
                while cursor < len(raw) and raw[cursor] == 255:
                    cursor += 1
                if cursor >= len(raw):
                    fail("Truncated JPEG scan marker", "metadata")
                if raw[cursor] == 0 or 0xD0 <= raw[cursor] <= 0xD7:
                    position = cursor + 1
                    continue
                position = next_marker
                break
    if not ended:
        fail("JPEG end marker is missing", "metadata")
    return b"SNJ1" + b"".join(segments) + trailer


def metadata_options(raw, info):
    metadata = jpeg_metadata(raw)
    with Image.open(BytesIO(raw)) as source:
        if source.mode not in ("RGB", "L"):
            fail("JPEG color mode needs a separately qualified promotion", "metadata")
        try:
            orientation = source.getexif().get(274, 1)
        except (OSError, ValueError, SyntaxError) as error:
            raise GameAssetError(
                "metadata", "JPEG EXIF cannot be preserved safely"
            ) from error
        if type(orientation) is not int or orientation != 1:
            fail("Nontrivial EXIF orientation requires explicit handling", "metadata")
        options = {}
        exif = source.info.get("exif")
        if exif is not None:
            if (
                type(exif) is not bytes
                or not exif.startswith(b"Exif\0\0")
                or len(exif) > MAX_METADATA
            ):
                fail("Unsupported JPEG EXIF envelope", "metadata")
            options["exif"] = exif
        icc = source.info.get("icc_profile")
        if icc is not None:
            if (
                type(icc) is not bytes
                or not 128 <= len(icc) <= MAX_METADATA
                or icc[36:40] != b"acsp"
                or struct.unpack_from(">I", icc)[0] != len(icc)
                or icc[16:20] != b"RGB "
            ):
                fail(
                    "JPEG ICC color space needs a separately qualified promotion",
                    "metadata",
                )
            options["icc_profile"] = icc
        dpi = source.info.get("dpi")
        if dpi is not None:
            if (
                type(dpi) is not tuple
                or len(dpi) != 2
                or any(
                    type(n) not in (int, float, IFDRational) or not 0 < n < 100000
                    for n in dpi
                )
            ):
                fail("Invalid JPEG display density", "metadata")
            options["dpi"] = tuple(float(n) for n in dpi)
        comment = source.info.get("comment")
        if type(comment) is bytes and b"\0" not in comment:
            info.add_text("Comment", comment.decode("latin1"))
    info.add(b"snJm", metadata)
    return options


class NKLosslessJpeg:
    api_version = 1
    codec_id = "vn_nknoevl_extra:directx-jpeg-png-lossless"
    version = "1.0.0"
    can_write = True
    parallel_decode = True

    def __init__(self):
        self.raster = RasterImageCodec(self.codec_id, self.version)

    @staticmethod
    def validate_config(config):
        if (
            not isinstance(config, Mapping)
            or len(config) != 1
            or type(config.get("variant")) is not str
            or config.get("variant") != VARIANT
        ):
            fail(
                "Select the explicitly qualified NekoNovel DirectX SDL_image JPEG/PNG loader",
                "config",
            )

    @staticmethod
    def native_format(raw):
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            fail("Image exceeds its native byte budget", "limit")
        if raw.startswith(PNG):
            return "png"
        if raw.startswith(b"\xff\xd8"):
            return "jpeg"
        fail("Promotion variant accepts native JPEG or PNG signatures only")

    def decode(self, raw, config):
        self.validate_config(config)
        source = self.raster.decode(raw, {"format": self.native_format(raw)})
        return ImageDocument(self.codec_id, raw, source.frames)

    def checked(self, document, raw):
        if (
            type(document) is not ImageDocument
            or type(document.codec_id) is not str
            or document.codec_id != self.codec_id
            or document.state is not None
            or type(document.api_version) is not int
            or document.api_version != 1
        ):
            fail("Promotion requires its original image document", "snapshot")
        source = self.raster.decode(raw, {"format": self.native_format(raw)})
        if (
            document.raw != raw
            or type(document.frames) is not tuple
            or len(document.frames) != len(source.frames)
        ):
            fail("Promotion frame snapshot changed", "snapshot")
        for a, b in zip(document.frames, source.frames, strict=True):
            if (
                type(a) is not ImageFrame
                or type(a.frame_id) is not str
                or type(a.png) is not bytes
                or type(a.width) is not int
                or type(a.height) is not int
                or (a.frame_id, a.png, a.width, a.height)
                != (b.frame_id, b.png, b.width, b.height)
                or type(a.state) is not MappingProxyType
                or len(a.state) != 5
            ):
                fail("Promotion frame snapshot changed", "snapshot")
            copied = {}
            for ordinal, (key, value) in enumerate(a.state.items()):
                if (
                    ordinal >= 5
                    or type(key) is not str
                    or key not in b.state
                    or type(value) is not type(b.state[key])
                ):
                    fail("Promotion view metadata changed", "snapshot")
                copied[key] = value
            if copied != dict(b.state):
                fail("Promotion view metadata changed", "snapshot")
        return source

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or type(document.raw) is not bytes:
            fail("Promotion requires original immutable image bytes", "snapshot")
        raw = document.raw
        source = self.checked(document, raw)
        frames = {f.frame_id: f for f in source.frames}
        if not isinstance(replacements, Mapping) or not 0 <= len(replacements) <= len(
            frames
        ):
            fail("Promotion requires bounded frame replacements", "mapping")
        changes = {}
        seen = set()
        declared = len(replacements)
        for ordinal, pair in enumerate(replacements.items()):
            if (
                ordinal >= len(frames)
                or type(pair) not in (tuple, list)
                or len(pair) != 2
            ):
                fail("Replacement mapping changed during capture", "mapping")
            key, value = pair
            if (
                type(key) is not str
                or key not in frames
                or key in seen
                or type(value) is not bytes
            ):
                fail("Invalid promotion frame replacement", "mapping")
            seen.add(key)
            width, height, pixels = decode_png_rgba(value)
            frame = frames[key]
            if (width, height) != (frame.width, frame.height):
                fail("Replacement dimensions must remain unchanged")
            if pixels != decode_png_rgba(frame.png)[2]:
                changes[key] = (value, pixels)
        if declared != len(seen) or declared != len(replacements):
            fail("Replacement mapping changed during capture", "mapping")
        self.checked(document, raw)
        if not changes:
            return raw
        with Image.open(BytesIO(raw)) as opened:
            canvas = opened.convert("RGBA")
        try:
            for key, (_png, pixels) in changes.items():
                frame = frames[key]
                view = frame.state
                with Image.frombytes(
                    "RGBA", (frame.width, frame.height), pixels
                ) as tile:
                    canvas.paste(tile, (view["x"], view["y"]))
            if canvas.getextrema()[3] != (255, 255):
                fail(
                    "JPEG promotion must retain fully opaque pixels", "nonrepresentable"
                )
            if self.native_format(raw) == "png":
                result = self.raster.encode(
                    source,
                    {key: value[0] for key, value in changes.items()},
                    {"format": "png"},
                )
            else:
                info = PngImagePlugin.PngInfo()
                options = metadata_options(raw, info)
                output = BoundedOutput()
                with canvas.convert("RGB") as rgb:
                    rgb.save(
                        output, format="PNG", pnginfo=info, compress_level=6, **options
                    )
                result = output.getvalue()
            verified = self.raster.decode(result, {"format": "png"})
            if len(verified.frames) != len(source.frames):
                fail("Promoted PNG changed its spatial views", "verification")
            for before, after in zip(source.frames, verified.frames, strict=True):
                x, y = before.state["x"], before.state["y"]
                with canvas.crop(
                    (x, y, x + before.width, y + before.height)
                ) as expected:
                    if decode_png_rgba(after.png)[2] != expected.tobytes():
                        fail(
                            "Promoted PNG did not preserve exact target pixels",
                            "verification",
                        )
            self.checked(document, raw)
            return result
        finally:
            canvas.close()
