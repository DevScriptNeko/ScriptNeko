# SPDX-License-Identifier: GPL-3.0-only
"""Native CRN image contract with exact BC palette edits and entropy packing."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack
from scriptneko.sdk import GameAssetError, ImageDocument
from . import native_crunch
from .exact_textures import ExactBc1TextureCodec, ExactBc3TextureCodec, BC1, BC3
from .freeze import mapping
from .snapshot import same

VARIANT = "unity-crunch-native-blocks-exact-v1"


@dataclass(frozen=True)
class Snapshot:
    info: object
    inner: ImageDocument


class NativeCrunchImage:
    api_version, version, can_write, parallel_decode = 1, "1.0.0", True, True
    codec_id = "vn_unity_container:crunch-exact-image"

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            raise GameAssetError("config", "Select exact native Crunch block editing")

    def leaf(self, info):
        c = (
            ExactBc1TextureCodec(self.cancellation)
            if info.native_format == 28
            else ExactBc3TextureCodec(self.cancellation)
        )
        return c, dict(
            variant=BC1 if info.native_format == 28 else BC3, unity_version="5.5.0f3"
        )

    def decode(self, raw, config):
        self.validate_config(config)
        self.check()
        info, blocks = native_crunch.unpack(raw)
        count = sum(map(len, blocks))
        # Own temporary carrier, not a game object. It uses the already qualified
        # inline layout to share view orientation, mip tiling and palette checks.
        prefix = (
            bytes(4)
            + pack(
                "<iiiii",
                info.width,
                info.height,
                count,
                10 if info.native_format == 28 else 12,
                info.levels,
            )
            + bytes(4)
            + pack("<ii", 1, 2)
            + bytes(24)
            + pack("<i", count)
        )
        c, cfg = self.leaf(info)
        inner = c.decode(prefix + b"".join(blocks) + bytes(12), cfg)
        self.check()
        return ImageDocument(self.codec_id, raw, inner.frames, Snapshot(info, inner))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        try:
            targets = mapping(replacements, 128)
        except ValueError as e:
            raise GameAssetError("mapping", "Invalid native Crunch frame edits") from e
        if type(document) is not ImageDocument or document.codec_id != self.codec_id:
            raise GameAssetError(
                "snapshot", "Expected the original native Crunch image"
            )
        before = self.decode(document.raw, config)
        if not same(before, document):
            raise GameAssetError("snapshot", "Native Crunch snapshot changed")
        c, cfg = self.leaf(before.state.info)
        edited = c.encode(before.state.inner, targets, cfg)
        if edited == before.state.inner.raw:
            return document.raw
        inner = c.decode(edited, cfg)
        layout = inner.state.layout
        at = layout.pixel_offset
        blocks = []
        for w, h in before.state.info.geometry():
            size = (
                ((w + 3) // 4)
                * ((h + 3) // 4)
                * (8 if before.state.info.native_format == 28 else 16)
            )
            blocks.append(edited[at : at + size])
            at += size
        result = native_crunch.pack_blocks(before.state.info, tuple(blocks))
        # Exact block equality is checked in pack_blocks; this also verifies the
        # public view dimensions, identities and resulting PNG bytes.
        after = self.decode(result, config)
        if not same(after.frames, inner.frames):
            raise GameAssetError(
                "image", "Native Crunch output changed a selected or unselected view"
            )
        self.check()
        return result
