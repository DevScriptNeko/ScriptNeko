# SPDX-License-Identifier: GPL-3.0-only
"""Extend exact scene rebuilding to the paired Texture2D-only carriers."""

import json
from pathlib import Path

from .cubemap_package import DATA

from .expanded_static_scene import SilverExpandedStaticScenePackage,scene_config as expanded_config


PACKAGE = 'vn_silver_case_cubemap:silver-unity54-all-stock-static-scenes'
VARIANT = 'silver-unity54-all-stock-static-scenes-v1'
from .remaining_scene_pins import ADDITIONAL, ADDITIONAL_UI


def scene_config(leaf):
    return dict(expanded_config(leaf),variant=VARIANT)


class SilverAllStaticScenePackage(SilverExpandedStaticScenePackage):
    codec_id = PACKAGE
    variant = VARIANT
    stock_hashes = SilverExpandedStaticScenePackage.stock_hashes | {
        leaf:tuple(row['files'][DATA+leaf+suffix]['sha256'] for suffix in ('','.resS')) for leaf,row in ADDITIONAL.items()}
    stock_extents = SilverExpandedStaticScenePackage.stock_extents | {
        leaf:(row['files'][DATA+leaf]['bytes'],row['files'][DATA+leaf+'.resS']['bytes'],{}) for leaf,row in ADDITIONAL.items()}
    stock_textures = SilverExpandedStaticScenePackage.stock_textures | {leaf:row['texture2d'] for leaf,row in ADDITIONAL.items()}
    stock_cubes = SilverExpandedStaticScenePackage.stock_cubes | dict.fromkeys(ADDITIONAL,())
    stock_ui = SilverExpandedStaticScenePackage.stock_ui | {leaf:rows for leaf,rows in ADDITIONAL_UI.items() if leaf in ADDITIONAL}
