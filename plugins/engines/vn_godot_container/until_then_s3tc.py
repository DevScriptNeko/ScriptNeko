# SPDX-License-Identifier: GPL-3.0-only
"""Explicit Godot GST2 DXT1/DXT5 mip and RA→RG normal-map views."""
from hashlib import sha256
from struct import unpack_from

from . import ctex as limits
from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_bc1_rgba, decode_bc3_rgba,
    decode_png_rgba, encode_bc1_indices, encode_bc3_palette_indices, encode_rgba_png,
)

VARIANT = "gst2-until-then-plain-dxt1-dxt5-mips-v1"
CONFIG = {"variant": VARIANT}
BLOCK_BYTES = {17: 8, 19: 16, 34: 16}


def fail(code, message):
    raise GameAssetError(code, message)


def mip_extents(raw):
    if type(raw) is not bytes or not 60 <= len(raw) <= limits.MAX_NATIVE or raw[:4] != b"GST2":
        fail("variant", "Select the exact bounded Godot GST2 S3TC carrier")
    version, width, height, flags, mip_limit, a, b, c = unpack_from("<8I", raw, 4)
    storage, padded_width, padded_height, mips, descriptor = unpack_from("<IHHII", raw, 36)
    if (version != 1 or storage != 0 or descriptor not in BLOCK_BYTES or mip_limit != 0xffffffff
            or flags != (0x00800000 if descriptor == 34 else 0x0c800000) or a or b or c
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or padded_width * padded_height > limits.MAX_PIXELS
            or (padded_width, padded_height) != ((width + 3) // 4 * 4, (height + 3) // 4 * 4)
            or mips != max(padded_width, padded_height).bit_length() - 1):
        fail("variant", "Unknown Godot S3TC options, GPU padding or mip chain")
    result, start, pixels = [], 52, 0
    for level in range(mips + 1):
        w, h = max(1, padded_width >> level), max(1, padded_height >> level)
        count = (w + 3) // 4 * ((h + 3) // 4) * BLOCK_BYTES[descriptor]
        pixels += w * h
        if start + count > len(raw) or pixels > limits.MAX_CHAIN_PIXELS:
            fail("bounds", "Godot S3TC mip block sizes exceed the source boundaries")
        result.append((f"mip-{level:02d}", w, h, start, count))
        start += count
    if start != len(raw):
        fail("bounds", "Unknown trailing bytes follow the complete Godot S3TC chain")
    return descriptor, tuple(result)


def normal_map_view(raw_pixels):
    rgba = bytearray(len(raw_pixels))
    rgba[0::4] = raw_pixels[0::4]
    rgba[1::4] = raw_pixels[3::4]
    rgba[3::4] = b"\xff" * (len(raw_pixels) // 4)
    return bytes(rgba)


def storage_pixels(view, baseline):
    if any(view[2::4]) or view[3::4].count(255) != len(view) // 4:
        fail("representability", "Only red and green of the native normal map can change")
    raw_pixels = bytearray(baseline)
    raw_pixels[0::4] = view[0::4]
    raw_pixels[3::4] = view[1::4]
    return bytes(raw_pixels)


class UntilThenS3TC:
    api_version = 1
    version = "1.0.0"
    codec_id = "vn_godot_container:gst2-until-then-s3tc"
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        config = limits.capture_map(config, {"variant"}, 1)
        if set(config) != {"variant"} or type(config["variant"]) is not str or config["variant"] != VARIANT:
            fail("config", "Select explicitly qualified DXT1/DXT5 GST2 mip views")

    def decode(self, raw, config):
        self.validate_config(config)
        descriptor, extents = mip_extents(raw)
        frames, output_bytes = [], 0
        for frame_id, w, h, start, count in extents:
            self.check()
            native = raw[start:start + count]
            rgba = (decode_bc1_rgba(native, w, h) if descriptor == 17 else
                    decode_bc3_rgba(native, w, h, cancellation=self.cancellation))
            if descriptor == 34:
                rgba = normal_map_view(rgba)
            png = encode_rgba_png(w, h, rgba)
            output_bytes += len(png)
            if len(png) > limits.MAX_PNG or output_bytes > limits.MAX_VIEW:
                fail("limit", "S3TC editable PNG views exceed their byte budget")
            frames.append(ImageFrame(frame_id, png, w, h, state=(start, count)))
        return ImageDocument(self.codec_id, raw, tuple(frames), (sha256(raw).digest(), extents, descriptor))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        supplied = limits.capture_document(document)
        if supplied[0] != self.codec_id:
            fail("snapshot", "S3TC requires the original image document")
        known = {frame[0]: frame for frame in supplied[2]}
        target = limits.capture_map(replacements, known, len(known))
        if not limits.same(limits.capture_document(document), supplied):
            fail("snapshot", "S3TC input changed while capturing replacements")
        fresh = self.decode(supplied[1], config)
        if not limits.same(limits.capture_document(fresh), supplied):
            fail("snapshot", "S3TC input differs from a fresh native snapshot")
        if not target:
            return fresh.raw
        descriptor, extents = mip_extents(fresh.raw)
        output, requested, total = bytearray(fresh.raw), {}, 0
        for frame_id, w, h, at, count in extents:
            if frame_id not in target:
                continue
            png = target[frame_id]
            if type(png) is not bytes or not 33 <= len(png) <= limits.MAX_PNG:
                fail("image", "S3TC replacements require immutable PNG bytes")
            total += len(png)
            if total > limits.MAX_TARGET:
                fail("limit", "S3TC replacement total exceeds its byte budget")
            self.check()
            width, height, rgba = decode_png_rgba(png)
            if (width, height) != (w, h):
                fail("geometry", "S3TC mip must retain its native padded geometry")
            native = fresh.raw[at:at + count]
            if descriptor == 34:
                original = decode_bc3_rgba(native, w, h, cancellation=self.cancellation)
                rgba_in_storage = storage_pixels(rgba, original)
            else:
                rgba_in_storage = rgba
            encoded = (encode_bc1_indices(native, w, h, rgba_in_storage) if descriptor == 17 else
                       encode_bc3_palette_indices(native, w, h, rgba_in_storage, cancellation=self.cancellation))
            output[at:at + count] = encoded
            requested[frame_id] = rgba
        rebuilt = self.decode(bytes(output), config)
        for old, new in zip(fresh.frames, rebuilt.frames, strict=True):
            self.check()
            if old.frame_id != new.frame_id or old.state != new.state:
                fail("geometry", "S3TC output changed the native image view layout")
            if old.frame_id in requested:
                if limits.decode_png_rgba(new.png)[2] != requested[old.frame_id]:
                    fail("verify", "S3TC replacement differs from the requested exact pixels")
            elif new.png != old.png:
                fail("verify", "An unselected S3TC mip changed")
        if not limits.same(limits.capture_document(document), supplied):
            fail("snapshot", "S3TC input changed during encoding")
        return rebuilt.raw
