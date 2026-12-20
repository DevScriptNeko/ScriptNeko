# SPDX-License-Identifier: GPL-3.0-only
"""Project all exact Silver Case scene cubemaps with sibling UI and Texture2D objects."""

from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath

from .cubemap_package import Cube, DATA, UNITY
from plugins.vn_unity_container.coffee2_stream_package import TextRecord
from plugins.vn_unity_container.grasshopper_native import GrasshopperScenePackage, fail
from plugins.vn_unity_container.silver_case_ui_package import ui_objects, verify_replacement
from scriptneko.sdk import ArchiveMember

from .joint_static_scene import SilverJointScenePackage


PACKAGE = 'vn_silver_case_cubemap:silver-unity54-expanded-static-scenes'
VARIANT = 'silver-unity54-expanded-stock-static-scenes-v1'
from .expanded_static_stock import SCENES, UI


@dataclass(frozen=True)
class PinnedCube(Cube):
    stream_field: int

    @property
    def offset_field(self):
        return self.stream_field


def stock_cubes(rows):
    return tuple(PinnedCube(row['path_id'],row['serialized_descriptor_bytes'],row['width'],row['mips'],row['format'],
                            row['offset'],row['length'],row['serialized_member_sha256'],row['stream_sha256'],
                            row['descriptor_stream_field']) for row in rows)


def scene_config(leaf):
    asset = DATA+leaf
    return {'variant':VARIANT,'unity_version':UNITY,'asset_file':asset,'resource_files':(asset+'.resS',),'text_members':()}


class SilverExpandedStaticScenePackage(SilverJointScenePackage):
    codec_id = PACKAGE
    variant = VARIANT
    stock_hashes = {leaf:tuple(entry['files'][DATA+leaf+suffix]['sha256'] for suffix in ('','.resS'))
                    for leaf,entry in SCENES.items()}
    stock_extents = {leaf:(entry['files'][DATA+leaf]['bytes'],entry['files'][DATA+leaf+'.resS']['bytes'],
                          {row['path_id']:row['serialized_relative_offset'] for row in entry['cubemaps']})
                     for leaf,entry in SCENES.items()}
    stock_textures = {leaf:entry['texture2d'] for leaf,entry in SCENES.items()}
    stock_cubes = {leaf:stock_cubes(entry['cubemaps']) for leaf,entry in SCENES.items()}
    stock_ui = UI

    @classmethod
    def validate_config(cls,config):
        GrasshopperScenePackage.validate_config.__func__(cls,config)
        asset = config['asset_file']
        filename = PurePosixPath(asset).name
        if asset!=DATA+filename or filename not in cls.stock_hashes:
            fail('config','Select an exact verified Silver Case scene pair')

    def extra_members(self,sources,base,filename,stock_asset):
        expected = {int(key):tuple(values) for key,values in self.stock_ui.get(filename,{}).items()}
        if not expected:
            return (),{}
        asset = DATA+filename
        native = base.state.asset_index
        result = []
        for item,offset,prefix in ui_objects(self.serialized,sources[asset],native,set(expected)):
            record = item.state
            previous,stock_size = expected[record.path_id]
            if (previous,stock_size)!=(record.relative_offset,record.size):
                if offset<stock_asset:
                    fail('lineage','Silver Case edited UI needs its canonical appended record')
                prior = self.serialized.read(sources[asset],native.state.data_offset+previous,stock_size)
                changed = self.serialized.read(sources[asset],offset,record.size)
                verify_replacement(prior,changed)
            result.append(ArchiveMember(item.key,item.name,item.size,TextRecord(asset,offset,prefix,b'')))
        return tuple(result),expected

    def validate_text_replacement(self,entry,original,raw):
        verify_replacement(original,raw)
