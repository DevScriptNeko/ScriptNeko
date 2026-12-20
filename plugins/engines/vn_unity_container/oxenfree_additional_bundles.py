"""Bounded native storage for the OXENFREE dialogue and note bundles.

SPDX-License-Identifier: GPL-3.0-only
"""
from scriptneko.sdk import GameAssetError

from .extended_bundle import PlainUnityFSArchiveCodec
from .oxenfree_assets import OxenfreeDialogueArchive, OxenfreeTextureArchive, UNITY
from .oxenfree_contextual import OxenfreeContextPackage, ROOT


BUNDLE_ROOT = ROOT + 'StreamingAssets/AssetBundles/'
DIALOGUES = frozenset(BUNDLE_ROOT + name for name in (
    'beacha_truthorslap', 'beacha_truthorslap_original', 'underwater2_6am_conversationa',
))
NOTES = BUNDLE_ROOT + 'collectablenotemanager'


class MediumLzmaBundle(PlainUnityFSArchiveCodec):
    """The pinned native LZMA block followed by optional rebuilt raw blocks."""
    range_cache_limit = 48 * 1024**2

    @staticmethod
    def _stored_block_limit(method):
        return 12 * 1024**2 if method == 1 else PlainUnityFSArchiveCodec._stored_block_limit(method)

    def inspect(self, source, config):
        index = super().inspect(source, config)
        snapshot = index.state
        player, offset = self._string(source, 12)
        engine, _ = self._string(source, offset)
        if (snapshot.format != 8 or snapshot.flags != 0x243 or player != b'5.x.x'
                or engine != UNITY.encode('ascii') or not snapshot.blocks
                or snapshot.blocks[0].flags != 0x41
                or any(block.flags for block in snapshot.blocks[1:])):
            raise GameAssetError('variant', 'Expected the OXENFREE medium LZMA bundle layout')
        return index


class MediumDialogueArchive(OxenfreeDialogueArchive):
    bundle_type = MediumLzmaBundle


class OxenfreeMediumContextPackage(OxenfreeContextPackage):
    codec_id = 'vn_unity_container:oxenfree-medium-dialogue-package'

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.dialogue = MediumDialogueArchive(cancellation)

    def child(self, path):
        if path not in DIALOGUES:
            raise GameAssetError('sources', 'Unknown OXENFREE medium dialogue source filename')
        return super().child(path)


class OxenfreeNoteTextureArchive(OxenfreeTextureArchive):
    codec_id = 'vn_unity_container:oxenfree-note-textures'

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.bundle = MediumLzmaBundle(cancellation)
