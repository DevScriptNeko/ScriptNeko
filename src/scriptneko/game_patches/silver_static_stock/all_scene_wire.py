# SPDX-License-Identifier: GPL-3.0-only
"""Bind the expanded scene writer to all verified scene pairs."""

from functools import partial

from scriptneko.game_patches import midblock_window,short_resize_stock_delta

from . import expanded_static_wire
from plugins.vn_silver_case_cubemap.all_scene_static import ADDITIONAL,SilverAllStaticScenePackage,scene_config


PROFILE = ('profile_the_silver_case:windows-steam-476650-full-static-scene-corpus','2.15.0')
FILES = expanded_static_wire.FILES | {name:{'size':entry['bytes'],'sha256':entry['sha256']}
                                     for source in ADDITIONAL.values() for name,entry in source['files'].items()}
algorithm = partial(expanded_static_wire.algorithm,stock_files=FILES)
write = partial(expanded_static_wire.write,stock_files=FILES,archive=SilverAllStaticScenePackage,
                config_for=scene_config,profile_id=PROFILE)


def needs_short(plan,outputs):
    return any(row['name'] in FILES and short_resize_stock_delta.valid_sizes(row['size'],outputs[row['name']]['size'])
               for row in plan['files'])


def needs_midblock(plan,outputs):
    return any(row['name'] in FILES and midblock_window.valid_sizes(row['size'],outputs[row['name']]['size'])
               for row in plan['files'])
