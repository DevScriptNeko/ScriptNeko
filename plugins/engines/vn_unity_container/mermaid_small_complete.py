# SPDX-License-Identifier: GPL-3.0-only
"""Exact small paired Unity6 native raw/BC/Crunch texture graphs."""

import re
from scriptneko.sdk import GameAssetError
from .circus_storage import CONFIG, BLOCK
from .mermaid_large import MermaidLargeBundle, MermaidLargeLeaf
from .mermaid_complete import MermaidCompleteLeaf, MermaidVariableBundle
from .mermaid_archives import UNITY
from .offset_archive import OffsetArchive


class MermaidSmallBundle(MermaidLargeBundle):
    def inspect(self, source, config=CONFIG):
        outer = self._inspect(source, config)
        s = outer.state
        player, at = self._string(source, 12)
        engine, _ = self._string(source, at)
        if (
            s.format != 8
            or s.flags != 0x243
            or any(s.metadata[:16])
            or any(s.header_padding + s.data_padding)
            or len(s.nodes) != 2
            or player != b"5.x.x"
            or engine != UNITY.encode("ascii")
        ):
            raise GameAssetError(
                "variant", "Expected the exact small paired Mermaid Unity6 layout"
            )
        cab, res = s.nodes
        if (
            cab.offset
            or cab.flags != 4
            or not re.fullmatch(rb"CAB-[0-9a-f]{32}", cab.name)
            or res.flags
            or res.name != cab.name + b".resS"
            or cab.size != res.offset
            or res.offset + res.size != s.expanded
            or not 0 < res.size
            or s.expanded > 256 * 1024**2
        ):
            raise GameAssetError(
                "variant",
                "Small Mermaid texture nodes must retain their bounded paired layout",
            )
        if not s.blocks or any(
            b.flags not in (0, 3) or not 0 < b.expanded <= BLOCK for b in s.blocks
        ):
            raise GameAssetError(
                "variant", "Small Mermaid requires bounded raw/LZ4HC data blocks"
            )
        return outer


class MermaidSmallBase(MermaidLargeLeaf):
    outer_type = MermaidSmallBundle
    allow_empty = True


class MermaidSmallVariable(MermaidVariableBundle):
    inspect = MermaidSmallBundle.inspect


class MermaidSmallCompleteLeaf(MermaidCompleteLeaf):
    codec_id = "vn_unity_container:mermaid-complete-small-native"
    variant = "mermaid-unity6-complete-small-native-v1"
    base_type = MermaidSmallBase
    writer_type = MermaidSmallVariable


class MermaidSmallCompleteArchive(OffsetArchive):
    codec_id = "vn_unity_container:mermaid-small-complete-texture-archive"
    variant = "mermaid-unity6-offset-complete-small-v1"
    padding_alignment = 4

    def __init__(self, cancellation=None):
        leaf = MermaidSmallCompleteLeaf(cancellation)
        super().__init__(leaf, {"variant": leaf.variant}, cancellation)
