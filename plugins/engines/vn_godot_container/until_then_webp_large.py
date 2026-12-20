# SPDX-License-Identifier: GPL-3.0-only
"""Native large CTEX WebP tiles, with independent mip edits."""
from hashlib import sha256
from struct import unpack_from

from . import ctex as base
from .image import CONFIG as STANDARD, MODE_MANUAL, LoaderFirstGST2ImageCodec, channel_format
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame

VARIANT = "gst2-until-then-large-webp-atlas-mips-v1"
CONFIG = {"variant": VARIANT}
MAX_DIMENSION = 11000
WEBP = {"format": "webp"}


def fail(code, message):
    raise GameAssetError(code, message)


class UntilThenLargeWebp(LoaderFirstGST2ImageCodec):
    codec_id = "vn_godot_container:gst2-until-then-large-webp"

    @staticmethod
    def validate_config(config):
        config = base.capture_map(config, {"variant"}, 1)
        if set(config) != {"variant"} or type(config["variant"]) is not str or config["variant"] != VARIANT:
            fail("config", "Select the explicitly tiled Until Then large WebP CTEX variant")

    def prepare(self, raw):
        self.check()
        if type(raw) is not bytes or not 56 <= len(raw) <= base.MAX_NATIVE or raw[:4] != b"GST2":
            fail("variant", "Select an explicitly bounded GST2 large atlas")
        version, width, height, flags, mip_limit, a, b, c = unpack_from("<8I", raw, 4)
        storage, native_w, native_h, mips, descriptor = unpack_from("<IHHII", raw, 36)
        if (version != 1 or storage != 2 or descriptor != 5 or mip_limit != 0xffffffff
                or a or b or c or flags not in (0x0c000000, 0x0c800000)
                or not 1 <= width <= MAX_DIMENSION or not 1 <= height <= MAX_DIMENSION
                or max(width, height) <= 8192 or width * height > base.MAX_PIXELS
                or (width, height) != (native_w, native_h)
                or mips not in (0, max(width, height).bit_length() - 1)
                or bool(mips) != bool(flags & base.HAS_MIPS)):
            fail("variant", "Large WebP dimensions, header or mip policy exceed the admitted shape")
        delegate = self.delegate()
        levels, channels, frames = [], [], []
        cursor, pixels, view_bytes = 52, 0, 0
        for ordinal in range(mips + 1):
            self.check()
            if cursor + 4 > len(raw):
                fail("bounds", "Large WebP mip length is truncated")
            length, = unpack_from("<I", raw, cursor)
            start = cursor + 4
            cursor = start + length
            w, h = max(1, width >> ordinal), max(1, height >> ordinal)
            pixels += w * h
            if not 30 <= length <= base.MAX_NATIVE or cursor > len(raw) or pixels > base.MAX_CHAIN_PIXELS:
                fail("bounds", "Large WebP mip extent exceeds its geometry or byte budget")
            native = raw[start:cursor]
            base.preflight_canvas(native, "webp", w, h)
            mode = channel_format(native, "webp")
            channels.append(mode)
            raster = delegate.decode(native, WEBP)
            view_digest = sha256()
            for tile in raster.frames:
                self.check()
                if (tile.state["native_width"], tile.state["native_height"]) != (w, h):
                    fail("geometry", "Large WebP tile belongs to a different native canvas")
                if channels[0] == "RGB" and mode == "RGBA":
                    base.require_opaque(base.decode_png_rgba(tile.png)[2])
                view_digest.update(sha256(tile.png).digest())
                view_bytes += len(tile.png)
                if (len(frames) >= 4096 or len(tile.png) > base.MAX_PNG
                        or view_bytes > base.MAX_VIEW):
                    fail("limit", "Large WebP views exceed their byte or tile-count bounds")
                frames.append(ImageFrame(f"mip-{ordinal}-{tile.frame_id}", tile.png, tile.width, tile.height,
                                         state=("mip-view", ordinal, tile.state["x"], tile.state["y"])))
            levels.append((native, raster, w, h, view_digest.digest()))
        if cursor != len(raw):
            fail("bounds", "Trailing data is not part of the admitted large WebP mip chain")
        snapshot = ("gst2-large-webp-atlas-snapshot-v1", self.version, len(raw), sha256(raw).digest(),
                    raw[:52], MODE_MANUAL, channels[0], descriptor,
                    tuple((w, h, len(native), sha256(native).digest(), visible)
                          for native, _, w, h, visible in levels), tuple(channels))
        document = ImageDocument(self.codec_id, raw, tuple(frames), snapshot)
        return document, levels, "webp", MODE_MANUAL, channels[0]

    def decode(self, raw, config):
        self.validate_config(config)
        return self.prepare(raw)[0]

    def encode(self, document, replacements, config):
        self.validate_config(config)
        return super().encode(document, replacements, STANDARD)
