"""Original raw Texture2D image projection. SPDX-License-Identifier: GPL-3.0-only

Only explicit Windows player layouts and uncompressed native channel formats.
Streamed sources are projected by the separate native package codec into the
ordinary inline Texture2D serialization; exported objects retain native format.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .serialized import Reader
from .snapshot import same
from .freeze import mapping as capture_mapping, configuration as capture_configuration

VARIANT = "texture2d-raw-player-inline-v1"
FORMATS = {1: 1, 3: 3, 4: 4, 5: 4, 14: 4}
MAX_BYTES = 128 * 1024**2
MAX_VIEWS = 64 * 1024**2
TILE = 2048


def fail(code, message):
    raise GameAssetError(code, message)


def engine_version(value):
    if type(value) is not str or len(value) > 64:
        fail("config", "Pin an exact supported Unity player version")
    if value in ('6000.0.31f1', '6000.0.46f1', '6000.0.59f2'):
        return 6000, 0
    match = re.fullmatch(r"(2017|2018|2019|2020|2021|2022)\.(\d+)\.\d+[abfp]\d+", value)
    if not match:
        fail("variant", "Unity raw Texture2D version is outside the documented layout")
    major, minor = int(match[1]), int(match[2])
    if (major == 2017 and minor < 3) or (major == 2022 and minor > 3):
        fail("variant", "This Texture2D layout excludes early 2017 and versions after 2022.3")
    return major, minor


def string(reader, maximum=1024):
    count = reader.count(maximum)
    try:
        value = reader.take(count).decode("utf-8", "strict")
    except UnicodeError as error:
        raise GameAssetError("metadata", "Texture2D strings must be strict UTF-8") from error
    if any(ord(char) < 32 for char in value):
        fail("metadata", "Texture2D name/path contains controls")
    reader.align()
    return value


@dataclass(frozen=True)
class Layout:
    unity_version: str
    name: str
    width: int
    height: int
    native_format: int
    mip_count: int
    byte_count: int
    pixel_offset: int
    stream_offset: int
    stream_path: str
    metadata_end: int
    prefix: bytes


def describe(prefix, unity_version, object_size, *, allow_blocks=False, allow_bc7=False, allow_streaming_mipmaps=False,
             allow_hdr=False):
    """Read bounded object metadata only; inline pixels need not be supplied."""
    major, minor = engine_version(unity_version)
    reader = Reader(prefix, 0)
    name = string(reader)
    if major < 6000:
        reader.take(4)  # forced fallback format, retained opaque
    reader.boolean()
    if 2020 < major < 6000 or (major == 2020 and minor >= 2):
        reader.boolean()
    reader.align()
    width, height, complete = (reader.number("i") for _ in range(3))
    stripped = reader.number("i") if major >= 2020 else 0
    native_format, mip_count = reader.number("i"), reader.number("i")
    reader.boolean()
    if major >= 2020:
        if reader.boolean():
            fail("variant", "Preprocessed platform Texture2D data remains opaque")
    mipmap_group = major >= 6000 or (major == 2022 and minor >= 2)
    if major > 2019 or (major == 2019 and minor >= 3):
        reader.boolean()
        if mipmap_group:
            reader.align()
    if mipmap_group:
        if string(reader):
            fail("variant", "Texture2D mipmap-limit groups remain opaque")
    if major > 2018 or (major == 2018 and minor >= 2):
        if reader.boolean() and not allow_streaming_mipmaps:
            fail("variant", "Streaming-mipmap Texture2D variants remain opaque")
    reader.align()
    if major > 2018 or (major == 2018 and minor >= 2):
        reader.take(4)
    image_count, dimension = reader.number("i"), reader.number("i")
    reader.take(12 + 12 + 8)  # filter/aniso/bias, wrap U/V/W, lightmap/color space
    if major > 2020 or (major == 2020 and minor >= 2):
        if reader.count(65536):
            fail("variant", "Platform-specific Texture2D blobs remain opaque")
        reader.align()
    inline_count = reader.count(MAX_BYTES)
    pixel_offset = reader.pos
    blocked = ((allow_blocks and native_format in (10, 12)) or (allow_bc7 and native_format == 25)
               or (allow_hdr and native_format == 24))
    stride = 8 if allow_hdr and native_format == 17 else FORMATS.get(native_format)
    if (stride is None and not blocked or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or image_count != 1 or dimension != 2 or stripped != 0
            or not 1 <= mip_count <= max(width, height).bit_length()):
        fail("variant", "Only bounded single-image2D raw Alpha8/RGB24/RGBA32/ARGB32/BGRA32 textures are admitted")
    mip_sizes = ((max(1, width >> level), max(1, height >> level)) for level in range(mip_count))
    if blocked:
        block_bytes = 8 if native_format == 10 else 16
        expected = sum(((w + 3) // 4) * ((h + 3) // 4) * block_bytes for w, h in mip_sizes)
    else:
        expected = sum(w * h * stride for w, h in mip_sizes)
    if expected > MAX_BYTES or complete != expected:
        fail("bounds", "Texture2D native mip-chain size differs from dimensions/format")
    stream_offset, stream_path = 0, ""
    if inline_count:
        if inline_count != expected or pixel_offset + inline_count > object_size:
            fail("bounds", "Texture2D inline mip data exceeds its object")
    else:
        stream_offset = reader.number("Q" if major >= 2020 else "I")
        count = reader.number("I")
        stream_path = string(reader, 4096)
        if count != expected or not stream_path or stream_offset > 16 * 1024**3:
            fail("bounds", "Texture2D streamed mip data has no exact bounded extent")
        if reader.pos > object_size:
            fail("bounds", "Texture2D streaming metadata exceeds its object")
    return Layout(unity_version, name, width, height, native_format, mip_count, expected,
                  pixel_offset, stream_offset, stream_path, reader.pos, prefix[:pixel_offset])


@dataclass(frozen=True)
class View:
    level: int
    native_offset: int
    native_width: int
    native_height: int
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class Snapshot:
    unity_version: str
    layout: Layout
    views: tuple


def rgba(raw, native_format):
    if native_format == 4:
        return raw
    count = len(raw) // FORMATS[native_format]
    output = bytearray(b"\xff" * (count * 4))
    if native_format == 1:
        output[3::4] = raw
    elif native_format == 3:
        output[0::4], output[1::4], output[2::4] = raw[0::3], raw[1::3], raw[2::3]
    elif native_format == 5:
        output[0::4], output[1::4], output[2::4], output[3::4] = raw[1::4], raw[2::4], raw[3::4], raw[0::4]
    else:
        output[0::4], output[1::4], output[2::4], output[3::4] = raw[2::4], raw[1::4], raw[0::4], raw[3::4]
    return bytes(output)


def native(rgba_bytes, native_format):
    count = len(rgba_bytes) // 4
    if native_format == 4:
        return rgba_bytes
    if native_format == 1:
        if any(rgba_bytes[channel::4] != b"\xff" * count for channel in range(3)):
            fail("representability", "Alpha8 edits must retain white RGB view channels")
        return rgba_bytes[3::4]
    if native_format == 3 and rgba_bytes[3::4] != b"\xff" * count:
        fail("representability", "RGB24 edits cannot introduce alpha")
    output = bytearray(count * FORMATS[native_format])
    if native_format == 3:
        output[0::3], output[1::3], output[2::3] = rgba_bytes[0::4], rgba_bytes[1::4], rgba_bytes[2::4]
    elif native_format == 5:
        output[0::4], output[1::4], output[2::4], output[3::4] = rgba_bytes[3::4], rgba_bytes[0::4], rgba_bytes[1::4], rgba_bytes[2::4]
    else:
        output[0::4], output[1::4], output[2::4], output[3::4] = rgba_bytes[2::4], rgba_bytes[1::4], rgba_bytes[0::4], rgba_bytes[3::4]
    return bytes(output)


class RawTextureCodec:
    api_version = 1
    codec_id = "vn_unity_container:texture2d-raw"
    version = "1.0.0"
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {"variant", "unity_version"} or config["variant"] != VARIANT:
            fail("config", "Select the explicit native inline raw Texture2D projection")
        engine_version(config["unity_version"])

    def decode(self, raw, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "Texture2D configuration cannot be captured safely") from error
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            fail("limit", "Native Texture2D object exceeds its byte budget")
        layout = describe(raw[:min(len(raw), 65536 + 8192)], config["unity_version"], len(raw))
        if layout.stream_path:
            fail("package_required", "Streamed Texture2D needs its exact native package projection")
        tail = raw[layout.pixel_offset + layout.byte_count:]
        if not 0 <= len(tail) <= 7 or any(tail):
            fail("variant", "Unknown inline Texture2D trailing metadata")
        frames, views, cursor, view_bytes = [], [], layout.pixel_offset, 0
        step = FORMATS[layout.native_format]
        for level in range(layout.mip_count):
            width, height = max(1, layout.width >> level), max(1, layout.height >> level)
            for y in range(0, height, TILE):
                for x in range(0, width, TILE):
                    w, h = min(TILE, width-x), min(TILE, height-y)
                    view = View(level, cursor, width, height, x, y, w, h)
                    # Unity raw rows originate at the bottom-left; editor views
                    # are top-left. No filtering/resizing/premultiplication.
                    tile = b"".join(raw[cursor + ((height-1-y-row)*width+x)*step:
                                         cursor + ((height-1-y-row)*width+x+w)*step] for row in range(h))
                    png = encode_rgba_png(w, h, rgba(tile, layout.native_format))
                    view_bytes += len(png)
                    if view_bytes > MAX_VIEWS or len(frames) >= 512:
                        fail("limit", "Texture2D editable views exceed the aggregate budget")
                    frames.append(ImageFrame(f"mip-{level:02d}-x{x:04d}-y{y:04d}", png, w, h, state=view))
                    views.append(view)
            cursor += width * height * step
        return ImageDocument(self.codec_id, raw, tuple(frames), Snapshot(config["unity_version"], layout, tuple(views)))

    def encode(self, document, replacements, config):
        try:
            config = capture_configuration(config)
            replacements = capture_mapping(replacements, 512)
        except ValueError as error:
            raise GameAssetError("mapping", "Texture2D inputs cannot be captured safely") from error
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail("snapshot", "Texture2D encode requires its original image snapshot")
        baseline = self.decode(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Texture2D public or opaque snapshot fields changed")
        known = {frame.frame_id: frame for frame in baseline.frames}
        if any(type(key) is not str or key not in known for key in replacements):
            fail("unknown_frame", "Texture2D replacement references an unknown frame")
        output = bytearray(baseline.raw)
        layout, step = baseline.state.layout, FORMATS[baseline.state.layout.native_format]
        changes = {}
        for key, incoming in replacements.items():
            if type(incoming) is not bytes:
                fail("image", "Texture2D replacement must be immutable PNG bytes")
            frame = known[key]
            width, height, pixels = decode_png_rgba(incoming)
            if (width, height) != (frame.width, frame.height):
                fail("geometry", "Texture2D edits retain their exact mip/tile dimensions")
            if pixels == decode_png_rgba(frame.png)[2]:
                continue
            native_bytes = native(pixels, layout.native_format)
            view = frame.state
            for row in range(height):
                start = view.native_offset + ((view.native_height-1-view.y-row)*view.native_width+view.x)*step
                output[start:start+width*step] = native_bytes[row*width*step:(row+1)*width*step]
            changes[key] = pixels
        if not changes:
            return baseline.raw
        result = bytes(output)
        checked = self.decode(result, config)
        for frame in checked.frames:
            expected = changes.get(frame.frame_id, decode_png_rgba(known[frame.frame_id].png)[2])
            if decode_png_rgba(frame.png)[2] != expected:
                fail("image", "Texture2D native write changed selected or unselected view pixels")
        return result
