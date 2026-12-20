# SPDX-License-Identifier: GPL-3.0-only
"""Exact Rose Guns Days 2 Windows Texture2D draft routes."""

from pathlib import PurePosixPath

from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout
from scriptneko.sdk import ArchiveIndex, GameAssetError


UNITY = '2022.3.62f2'
SPRITES = {'globalgamemanagers.assets':{3},'sharedassets0.assets':{25,26,27,28}}
MATERIAL_PROBES = {'resources.assets':{27,36}}


class Rose2Layout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class Rose2Package(Rose2Layout,Coffee2StreamPackage):
    codec_id = 'vn_unity_container:rose2-streamed-raster'
    unity_versions = (UNITY,)
    max_source = 192*1024**2
    max_group = 200*1024**2

    def inspect(self,sources,config,*,context):
        asset = PurePosixPath(config['asset_file']).name
        expected = (SPRITES|MATERIAL_PROBES).get(asset)
        if not expected or tuple(config['resource_files'])!=(config['asset_file']+'.resS',):
            raise GameAssetError('variant','Select the exact Rose2 native asset and its paired sidecar')
        native = super().inspect(sources,config,context=context)
        keys = {row.key for row in native.state.asset_index.members if row.state.path_id in expected and row.state.class_id==28}
        selected = tuple(row for row in native.members if row.key in keys)
        if len(selected)!=len(expected):
            raise GameAssetError('variant','A selected Rose2 Texture2D member did not match the observed layout')
        return ArchiveIndex(self.codec_id,selected,native.state)


class Rose2BC3(Rose2Layout,CorpseFactoryBc3):
    codec_id = 'vn_unity_container:rose2-bc3'
    variant = 'rose2-bc3-palette-v1'


class Rose2BC7(Rose2Layout,CorpseFactoryBc7):
    codec_id = 'vn_unity_container:rose2-bc7'
    variant = 'rose2-bc7-exact-v1'
