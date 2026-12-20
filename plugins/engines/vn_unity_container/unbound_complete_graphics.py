# SPDX-License-Identifier: GPL-3.0-only
"""Separate bounded append route for whole installed Unbound raster groups."""
from hashlib import sha256
from .unbound_plus_package import MultiPlus
from .archive import _size
from scriptneko.sdk import GameAssetError
from .freeze import mapping


class UnboundCompleteGraphics(MultiPlus):
    codec_id='vn_unity_container:unbound-complete-streamed-graphics'
    max_native_source=512*1024**2
    max_native_group=1024**3

    def inspect(self, sources, config, *, context):
        try:
            captured=mapping(sources,17)
        except ValueError as error:
            raise GameAssetError('mapping','Unstable complete native raster sources') from error
        if sum(_size(stream)for stream in captured.values())>self.max_native_group:
            raise GameAssetError('limit','Complete native raster input group exceeds its separate1GiB bound')
        return super().inspect(captured,config,context=context)

    def witness(self, stream):
        size=_size(stream)
        if not 0<=size<=self.max_native_source:
            raise GameAssetError('limit','Complete native raster input exceeds its separate512MiB bound')
        value=sha256()
        for block in self.serialized.blocks(stream,0,size):
            value.update(block)
        if _size(stream)!=size:
            raise GameAssetError('conflict','Native raster source changed during snapshot capture')
        return size,value.digest()
