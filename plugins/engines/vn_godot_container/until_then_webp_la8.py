# SPDX-License-Identifier: GPL-3.0-only
"""Candidate for Until Then WebP GST2 with an LA8 import descriptor."""
from dataclasses import replace
from hashlib import sha256
from struct import pack, unpack_from

from . import ctex as base
from .image import CONFIG as STANDARD, LoaderFirstGST2ImageCodec
from scriptneko.sdk import GameAssetError

VARIANT = "gst2-until-then-webp-luminance-alpha-v1"
CONFIG = {"variant": VARIANT}
UNIT_VARIANT = "gst2-until-then-webp-one-pixel-mip-flag-v1"


class UntilThenWebpLA8(LoaderFirstGST2ImageCodec):
    codec_id = "vn_godot_container:gst2-until-then-webp-la8"

    @staticmethod
    def validate_config(config):
        config = base.capture_map(config, {"variant"}, 1)
        if set(config) != {"variant"} or config["variant"] != VARIANT or type(config["variant"]) is not str:
            raise GameAssetError("config", "Select the exact Until Then WebP LA8 descriptor")

    def prepare(self, raw):
        # The 4.1.4 loader ignores the saved descriptor for the first decoded
        # PNG/WebP level and uses the actual decoded channel format instead.
        # Use the conservative parent parser's descriptor5 route privately and
        # restore the descriptor and fingerprint in the real public snapshot.
        if (type(raw) is not bytes or not 56 <= len(raw) <= base.MAX_NATIVE
                or raw[:4] != b"GST2" or unpack_from("<I", raw, 36)[0] != 2
                or unpack_from("<I", raw, 48)[0] != 1):
            raise GameAssetError("variant", "Expected WebP texture levels with the native LA8 descriptor")
        private = raw[:48] + b"\x05\0\0\0" + raw[52:]
        inner, levels, storage, mode, channels = super().prepare(private)
        for native, document, width, height, _ in levels:
            pixels = base.canvas(document, width, height)
            if pixels[0::4] != pixels[1::4] or pixels[0::4] != pixels[2::4]:
                raise GameAssetError("variant", "Observed Until Then WebP LA8 textures use grayscale luminance")
        state = list(inner.state)
        state[3], state[4], state[8] = sha256(raw).digest(), raw[:52], 1
        return replace(inner, raw=raw, state=tuple(state)), levels, storage, mode, channels

    def decode(self, raw, config):
        self.validate_config(config)
        return self.prepare(raw)[0]

    def encode(self, document, replacements, config):
        self.validate_config(config)
        return super().encode(document, replacements, STANDARD)


class UntilThenWebpUnitMip(LoaderFirstGST2ImageCodec):
    codec_id = "vn_godot_container:gst2-until-then-webp-unit-mip"

    @staticmethod
    def validate_config(config):
        config = base.capture_map(config, {"variant"}, 1)
        if set(config) != {"variant"} or config["variant"] != UNIT_VARIANT or type(config["variant"]) is not str:
            raise GameAssetError("config", "Select the exact Until Then one-pixel WebP mip flag variant")

    def prepare(self, raw):
        # A 1x1 chain has one level in total. The outer import mip flag can be
        # retained while actual native reads use the zero count after the base.
        if (type(raw) is not bytes or not 56 <= len(raw) <= base.MAX_NATIVE or raw[:4] != b"GST2"
                or unpack_from("<3I", raw, 8) != (1, 1, 0x0c800000)
                or unpack_from("<IHHII", raw, 36) != (2, 1, 1, 0, 4)):
            raise GameAssetError("variant", "Expected an exact single-pixel WebP with the outer mip flag")
        private = raw[:16] + pack("<I", 0x0c800000 ^ base.HAS_MIPS) + raw[20:]
        inner, levels, storage, mode, channels = super().prepare(private)
        state = list(inner.state)
        state[3], state[4] = sha256(raw).digest(), raw[:52]
        return replace(inner, raw=raw, state=tuple(state)), levels, storage, mode, channels

    def decode(self, raw, config):
        self.validate_config(config)
        return self.prepare(raw)[0]

    def encode(self, document, replacements, config):
        self.validate_config(config)
        return super().encode(document, replacements, STANDARD)
