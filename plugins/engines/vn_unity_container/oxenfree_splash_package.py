# SPDX-License-Identifier: GPL-3.0-only
"""Pair the scoped OXENFREE splash sidecar with its existing editable textures."""

from scriptneko.sdk import GameAssetError

from .oxenfree_assets import OxenfreeTextureWriter, UNITY
from .oxenfree_loose import OxenfreeLoosePackage


ASSET = 'OXENFREE_Data/sharedassets0.assets'
TEXTURES = ASSET + '.resS'
VIDEO = 'OXENFREE_Data/sharedassets0.resource'


class OxenfreeSplashPackage(OxenfreeLoosePackage):
    codec_id = 'vn_unity_container:oxenfree-loose-textures-splash'

    @staticmethod
    def validate_config(config):
        OxenfreeTextureWriter.validate_config(config)
        if (config['unity_version'] != UNITY or config['asset_file'] != ASSET
                or tuple(config['resource_files']) != (TEXTURES, VIDEO) or config.get('resource_aliases')):
            raise GameAssetError('config', 'Select the exact OXENFREE splash and texture carrier group')
