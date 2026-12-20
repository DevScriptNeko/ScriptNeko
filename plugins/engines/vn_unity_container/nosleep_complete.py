# SPDX-License-Identifier: GPL-3.0-only
"""Complete standard v6000 Texture2D routes; HDR payloads stay opaque."""

import re
from scriptneko.sdk import GameAssetError
from .nosleep_textures import (
    UNITY,
    NoSleepProjection,
    NoSleepWriter,
    NoSleepTextureArchive,
    NoSleepBc1,
    NoSleepBc3,
    NoSleepBc7,
)
from .texture import describe
from .exact_textures import MAX_PIXELS
from .mermaid_large import (
    MermaidLargeProjection,
    MermaidLargeRaw,
    MermaidLargeLeaf,
    MermaidLargeBundle,
)
from .circus_storage import CircusBundle, CONFIG, BLOCK
from .buried_native_graphics import BuriedNativeInlineRoot
from .texture_package import VARIANT as PACKAGE


class NoSleepAllLayout:
    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != UNITY:
            raise GameAssetError(
                "variant", "Select the qualified No Sleep Unity player"
            )
        layout = describe(
            prefix,
            unity_version,
            size,
            allow_blocks=True,
            allow_bc7=True,
            allow_streaming_mipmaps=True,
        )
        if (
            layout.native_format in (10, 12, 25)
            and sum(
                max(1, layout.width >> mip) * max(1, layout.height >> mip)
                for mip in range(layout.mip_count)
            )
            > MAX_PIXELS
        ):
            raise GameAssetError(
                "limit", "No Sleep texture exceeds its mip-view budget"
            )
        return layout


def inline_tail(self, source, offset, count):
    if not 16 <= count <= 19:
        return None
    tail = self.serialized.read(source, offset, count)
    return None if any(tail) else tail


def image_tail(tail):
    if not (0 <= len(tail) <= 3 or 16 <= len(tail) <= 19) or any(tail):
        raise GameAssetError(
            "variant", "Preserve native empty StreamingInfo and vector alignment"
        )


class NoSleepAllProjection(NoSleepAllLayout, NoSleepProjection):
    inline_tail = inline_tail


class NoSleepAllWriter(NoSleepAllLayout, NoSleepWriter):
    inline_tail = inline_tail
    max_source = 768 * 1024**2


class NoSleepAllBundle(NoSleepTextureArchive):
    codec_id = "vn_unity_container:nosleep-all-ldr-bundle"
    variant = "nosleep-unity6-all-standard-textures-v1"
    projection_type = NoSleepAllProjection
    writer_type = NoSleepAllWriter
    single_group = False

    @staticmethod
    def source_aliases(member, resources, index):
        roots = [m.name for m in index.members if m.state.flags == 4]
        return tuple(
            dict.fromkeys(
                (alias, resource)
                for resource in resources
                for alias in [
                    f"archive:/{resource}",
                    *(f"archive:/{root}/{resource}" for root in roots),
                ]
            )
        )


class NoSleepAllPhysical(NoSleepAllWriter):
    codec_id = "vn_unity_container:nosleep-all-ldr-physical"


class NoSleepAllInline(BuriedNativeInlineRoot):
    codec_id = "vn_unity_container:nosleep-all-ldr-inline"
    variant = "nosleep-unity6-inline-root-standard-textures-v1"
    parameters = dict(
        variant=PACKAGE,
        unity_version=UNITY,
        asset_file="inline.assets",
        resource_files=[],
    )

    def __init__(self, cancellation=None):
        self.native = NoSleepAllPhysical(cancellation)


class NoSleepAllLargeStorage(CircusBundle):
    """Only native UnityFS8 paired CAB/resS, at most 768 MiB expanded."""

    storage_read_limit = BLOCK
    block = MermaidLargeBundle.block
    rebuild_blocks = MermaidLargeBundle.rebuild_blocks

    def inspect(self, source, config=CONFIG):
        limit = 768 * 1024**2
        index = self._inspect(source, config, private_node_limit=limit)
        state = index.state
        player, at = self._string(source, 12)
        engine, _ = self._string(source, at)
        if (
            state.format != 8
            or state.flags != 0x243
            or any(state.metadata[:16])
            or any(state.header_padding + state.data_padding)
            or len(state.nodes) != 2
            or player != b"5.x.x"
            or engine != UNITY.encode()
        ):
            raise GameAssetError(
                "variant", "Select the exact large No Sleep CAB/resS structure"
            )
        cab, resource = state.nodes
        if (
            cab.offset
            or cab.flags != 4
            or not re.fullmatch(rb"CAB-[0-9a-f]{32}", cab.name)
            or resource.name != cab.name + b".resS"
            or resource.flags
            or cab.size != resource.offset
            or resource.offset + resource.size != state.expanded
            or state.expanded > limit
            or max(cab.size, resource.size) <= 256 * 1024**2
            or not state.blocks
            or any(
                b.flags not in (0, 3) or not 0 < b.expanded <= BLOCK
                for b in state.blocks
            )
        ):
            raise GameAssetError(
                "variant",
                "No Sleep large source extents are outside the qualified shape",
            )
        return index


class NoSleepAllLarge(MermaidLargeLeaf):
    codec_id = "vn_unity_container:nosleep-all-ldr-large"
    variant = "nosleep-unity6-all-standard-large-fixed-pixels-v1"
    outer_type = NoSleepAllLargeStorage
    projection_type = NoSleepAllProjection
    unity_version = UNITY


class NoSleepAllRaw(NoSleepAllLayout, MermaidLargeRaw):
    codec_id = "vn_unity_container:nosleep-all-ldr-raw"
    variant = "nosleep-unity6-all-standard-raw-v1"
    unity_version = UNITY
    validate_tail = staticmethod(image_tail)


class NoSleepAllBc1(NoSleepAllLayout, NoSleepBc1):
    codec_id = "vn_unity_container:nosleep-all-ldr-bc1"
    variant = "nosleep-unity6-all-standard-bc1-v1"
    validate_tail = staticmethod(image_tail)


class NoSleepAllBc3(NoSleepAllLayout, NoSleepBc3):
    codec_id = "vn_unity_container:nosleep-all-ldr-bc3"
    variant = "nosleep-unity6-all-standard-bc3-v1"
    validate_tail = staticmethod(image_tail)


class NoSleepAllBc7(NoSleepAllLayout, NoSleepBc7):
    codec_id = "vn_unity_container:nosleep-all-ldr-bc7"
    variant = "nosleep-unity6-all-standard-bc7-v1"
    validate_tail = staticmethod(image_tail)
