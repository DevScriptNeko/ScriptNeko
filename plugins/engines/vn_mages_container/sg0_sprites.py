# SPDX-License-Identifier: GPL-3.0-only
"""Paired raw Steam STEINS;GATE 0 atlas and layout, including authored overlay records."""
from dataclasses import dataclass
from io import BytesIO
from struct import unpack_from
from types import MappingProxyType

from PIL import Image

from .steam_sprite_assets import geometry
from .sprite_assets import (
    ARCHIVE_CONFIG, IMAGE_CONFIG, MAX_PAIR_BYTES, WIRE, SpriteArchive, SpriteImage, pack, unpack,
)
from .chara_atlas_archive import require
from scriptneko.sdk import ArchiveIndex, ArchiveMember, ImageDocument


ARCHIVE_VARIANT = "steam-825630-12814074-sprite-pairs-v1"
IMAGE_VARIANT = "steam-825630-12814074-sprite-opacity-v1"
ATLAS_COUNT = 769


@dataclass(frozen=True)
class SpritePair:
    atlas: ArchiveMember
    layout: ArchiveMember


def synchronize(layout, native_png, edited_png):
    with Image.open(BytesIO(native_png)) as old, Image.open(BytesIO(edited_png)) as new:
        require(old.format==new.format=="PNG" and old.size==new.size and old.n_frames==new.n_frames==1,
                "Steam sprite edit must preserve one PNG and its geometry")
        require(len(layout)>=8, "Short sprite layout")
        n,t = unpack_from("<II",layout)
        if len(layout)==8+12*n+16*t:
            # 502 layouts end at the tile table. No opacity bytes are stored.
            geometry(layout+bytes(t),old)
            return layout
        start,_,before,_ = geometry(layout,old)
        require(layout[start:]==before,"Stock Steam sprite opacity table differs from the atlas")
        _,_,after,_ = geometry(layout,new)
    return layout[:start]+after


class ZeroSpriteArchive(SpriteArchive):
    codec_id = "vn_mages_container:sg0-steam-sprite-atlas-pairs"

    def validate_config(self, config):
        require(dict(config)=={"variant":ARCHIVE_VARIANT},"Unexpected Steam STEINS;GATE 0 sprite archive variant")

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


class ZeroSpriteImage(SpriteImage):
    codec_id = "vn_mages_container:sg0-steam-sprite-png-with-opacity"

    def validate_config(self, config):
        require(dict(config)=={"variant":IMAGE_VARIANT},"Unexpected Steam STEINS;GATE 0 sprite image variant")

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
