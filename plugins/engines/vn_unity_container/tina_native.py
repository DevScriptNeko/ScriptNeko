"""Pinned Christmas Tina native raster routes; no game assets or execution.

SPDX-License-Identifier: GPL-3.0-only
"""

import re

from scriptneko.sdk import GameAssetError
from .archive import _size
from .circus_storage import CONFIG, BLOCK
from .coffee2_stream_package import Coffee2StreamPackage
from .mermaid_large import MermaidLargeBundle, MermaidLargeLeaf
from .naninovel_texture import NaninovelTextureLayout, NaninovelBlockTexture
from .freeze import mapping
from .snapshot import same

UNITY = "2017.4.25f1"
LIMIT = 1152 * 1024**2


class TinaLayout(NaninovelTextureLayout):
    unity_version = UNITY

    @classmethod
    def describe_texture(cls, prefix, unity_version, size):
        return NaninovelTextureLayout.describe_texture.__func__(
            cls, prefix, unity_version, size
        )

    @staticmethod
    def member_name(name, layout):
        name = NaninovelTextureLayout.member_name(name, layout)
        if layout.native_format not in (10, 12):
            return name.removesuffix(".texture2d") + ".raw.texture2d"
        return name


class TinaNativePhysical(TinaLayout, Coffee2StreamPackage):
    codec_id = "vn_unity_container:tina-native-physical"
    unity_versions = (UNITY,)
    offset_format = "I"
    max_source = LIMIT
    max_group = LIMIT

    def inspect(self, sources, config, *, context):
        try:
            sources = mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError(
                "mapping", "Invalid bounded Tina native source mapping"
            ) from error
        if sum(_size(s) for s in sources.values()) > LIMIT:
            raise GameAssetError(
                "limit", "Tina native group exceeds its private byte budget"
            )
        return super().inspect(sources, config, context=context)


class TinaNativeBundle(MermaidLargeBundle):
    def inspect(self, source, config=CONFIG):
        outer = self._inspect(source, config, private_node_limit=LIMIT)
        s = outer.state
        player, at = self._string(source, 12)
        engine, _ = self._string(source, at)
        if (
            s.format != 6
            or s.flags != 0x43
            or player != b"5.x.x"
            or engine != UNITY.encode("ascii")
            or any(s.metadata[:16])
            or any(s.header_padding + s.data_padding)
            or len(s.nodes) != 2
        ):
            raise GameAssetError(
                "variant", "Select the exact Tina UnityFS6 CAB/resS pair"
            )
        cab, resource = s.nodes
        if (
            cab.offset
            or cab.flags != 4
            or not re.fullmatch(rb"CAB-[0-9a-f]{32}", cab.name)
            or resource.flags
            or resource.name != cab.name + b".resS"
            or resource.offset != cab.size
            or resource.offset + resource.size != s.expanded
            or s.expanded > LIMIT
            or not s.blocks
            or any(
                b.flags not in (0, 3) or not 0 < b.expanded <= BLOCK for b in s.blocks
            )
        ):
            raise GameAssetError(
                "variant", "Tina native nodes or storage blocks differ"
            )
        return outer


class TinaNativeArchive(MermaidLargeLeaf):
    codec_id = "vn_unity_container:tina-native-raster-bundle"
    variant = "tina-unity2017-fixed-native-raster-pixels-v1"
    unity_version = UNITY
    outer_type = TinaNativeBundle
    projection_type = TinaNativePhysical

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if not same(index, fresh) or any(
            index._members_by_key.get(m.key) is not m for m in index.members
        ):
            raise GameAssetError(
                "conflict", "Tina native source or captured index changed"
            )
        return fresh.state.outer.state


class TinaNativeRaw(TinaLayout, NaninovelBlockTexture):
    codec_id = "vn_unity_container:tina-native-raw"
    variant = "tina-unity2017-raw-exact-v1"
    family = "raw"


class TinaNativeBc1(TinaLayout, NaninovelBlockTexture):
    codec_id = "vn_unity_container:tina-native-bc1"
    variant = "tina-unity2017-bc1-exact-palette-v1"
    family = "bc1"


class TinaNativeBc3(TinaLayout, NaninovelBlockTexture):
    codec_id = "vn_unity_container:tina-native-bc3"
    variant = "tina-unity2017-bc3-exact-palette-v1"
    family = "bc3"
