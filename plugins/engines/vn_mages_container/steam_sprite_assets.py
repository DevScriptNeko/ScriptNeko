# SPDX-License-Identifier: GPL-3.0-only
"""Paired raw Steam STEINS;GATE atlas and layout, including authored overlay records."""
from dataclasses import dataclass
from io import BytesIO
from struct import iter_unpack, unpack_from
from types import MappingProxyType

import numpy as np
from PIL import Image

from .sprite_assets import (
    ARCHIVE_CONFIG, IMAGE_CONFIG, MAX_PAIR_BYTES, WIRE, SpriteArchive, SpriteImage, pack, unpack,
)
from .chara_atlas_archive import require
from scriptneko.sdk import ArchiveIndex, ArchiveMember, ImageDocument


ARCHIVE_VARIANT = "steam-412830-4434295-sprite-pairs-v1"
IMAGE_VARIANT = "steam-412830-4434295-sprite-opacity-v1"
ATLAS_COUNT = 165


@dataclass(frozen=True)
class SpritePair:
    atlas: ArchiveMember
    layout: ArchiveMember


def geometry(layout, atlas):
    """Accept one proven grid, preserve exact variant records, recalculate opacity."""
    width,height = atlas.size
    require(32 <= width <= 8192 and 32 <= height <= 8192 and width*height <= 32*1024**2
            and width % 32 == height % 32 == 0 and len(layout)>=8,
            "Unexpected Steam sprite atlas geometry")
    variants,tiles = unpack_from("<II",layout)
    descriptor_end = 8+12*variants
    boundary = descriptor_end+16*tiles
    require(0 < variants <= 4096 and 0 < tiles <= 1_000_000 and len(layout)==boundary+tiles,
            "Unexpected Steam sprite layout record sizes")
    overlays = 0
    for _, secondary, metadata, kind, first, count in iter_unpack("<4BII",layout[8:descriptor_end]):
        normal = metadata==0 and kind in (0,0x20,0x30,0x40,0x60)
        overlay = secondary==0 and metadata==0x10 and kind==0x50
        require((normal or overlay) and first+count<=tiles,
                "Unexpected Steam sprite variant kind or tile span")
        overlays += overlay
    alpha = np.asarray(atlas.convert("RGBA").getchannel("A"))
    inner = alpha.reshape(height//32,32,width//32,32)[:,1:31,:,1:31].min(axis=(1,3))==255
    coordinates = []
    flags = bytearray()
    for dx,dy,x,y in iter_unpack("<4f",layout[descriptor_end:boundary]):
        require(all(float.is_integer(n) for n in (dx,dy,x,y)) and 1<=x<=width-31 and 1<=y<=height-31
                and (x-1)%32==(y-1)%32==0, "Steam sprite tiles must fit their pinned 32px atlas grid")
        xy = int(x),int(y)
        coordinates.append(xy)
        flags.append(int(inner[(xy[1]-1)//32,(xy[0]-1)//32]))
    return boundary, tuple(coordinates), bytes(flags), overlays


def synchronize(layout, native_png, edited_png):
    with Image.open(BytesIO(native_png)) as old, Image.open(BytesIO(edited_png)) as new:
        require(old.format==new.format=="PNG" and old.size==new.size and old.n_frames==new.n_frames==1,
                "Steam sprite edit must preserve one PNG and its geometry")
        start,_,before,_ = geometry(layout,old)
        require(layout[start:]==before,"Stock Steam sprite opacity table differs from the atlas")
        _,_,after,_ = geometry(layout,new)
    return layout[:start]+after


class SteamSpriteArchive(SpriteArchive):
    codec_id = "vn_mages_container:sg-steam-sprite-atlas-pairs"

    def validate_config(self, config):
        require(dict(config)=={"variant":ARCHIVE_VARIANT},"Unexpected Steam STEINS;GATE sprite archive variant")

    def inspect(self, source, config):
        self.validate_config(config)
        stock = self.mpk.inspect(source,ARCHIVE_CONFIG)
        members = {row.name.casefold():row for row in stock.members}
        require(len(members)==len(stock.members)==2*ATLAS_COUNT
                and all(entry.compression==0 for entry in stock.state.entries),
                "Unexpected Steam sprite archive directory or record mode")
        pairs = {}
        for atlas in (row for row in stock.members if row.name.casefold().endswith(".png")):
            layout = members.get(atlas.name[:-4].casefold()+"_.lay")
            require(layout is not None and WIRE.size+atlas.size+layout.size<=MAX_PAIR_BYTES,
                    "Native sprite atlas lacks a bounded companion layout")
            pairs[atlas.key] = SpritePair(atlas,layout)
        require(len(pairs)==len({pair.layout.key for pair in pairs.values()})==ATLAS_COUNT,
                "Steam sprite atlas and opacity tables do not pair uniquely")
        logical = tuple(ArchiveMember(key,pair.atlas.name,WIRE.size+pair.atlas.size+pair.layout.size)
                        for key,pair in pairs.items())
        return ArchiveIndex(self.codec_id,logical,(stock,MappingProxyType(pairs)))

    def rebuild(self, source, index, replacements, output, config):
        stock,pairs = self._checked(source,index,config)
        changes = {}
        for key,stream in replacements.items():
            self.mpk.cancellation.check()
            require(key in pairs,"Unknown Steam sprite atlas")
            replacement = bytearray()
            while part := stream.read(1024**2):
                self.mpk.cancellation.check()
                require(len(replacement)+len(part)<=MAX_PAIR_BYTES,"Steam sprite pair exceeds its export budget")
                replacement.extend(part)
            edited,edited_layout = unpack(bytes(replacement))
            pair = pairs[key]
            atlas,layout = self._read_pair(source,stock,pair)
            expected = synchronize(layout,atlas,edited)
            require(expected==edited_layout,"Steam sprite export changes layout outside its opacity table")
            changes[pair.atlas.key] = BytesIO(edited)
            if layout != expected:
                changes[pair.layout.key] = BytesIO(expected)
        self.mpk.rebuild(source,stock,changes,output,ARCHIVE_CONFIG)


class SteamSpriteImage(SpriteImage):
    codec_id = "vn_mages_container:sg-steam-sprite-png-with-opacity"

    def validate_config(self, config):
        require(dict(config)=={"variant":IMAGE_VARIANT},"Unexpected Steam STEINS;GATE sprite image variant")

    def encode(self, image, replacements, config):
        self.validate_config(config)
        require(type(image) is ImageDocument and image.codec_id==self.codec_id,"Expected a Steam sprite image")
        png,layout = unpack(image.raw)
        document = self.png.decode(png,IMAGE_CONFIG)
        require(document.frames==image.frames,"Steam sprite preview differs from stock")
        edited = self.png.encode(document,replacements,IMAGE_CONFIG)
        if edited==png:
            return image.raw
        return pack(edited,synchronize(layout,png,edited))
