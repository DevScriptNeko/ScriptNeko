# SPDX-License-Identifier: GPL-3.0-only
"""Native BC3 tiled editing for three exact WEE3 HD dimensions."""
from collections.abc import Mapping
from dataclasses import dataclass

from .freeze import mapping
from .snapshot import same
from .texture import describe
from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_bc3_rgba, decode_png_rgba,
    encode_bc3_palette_indices, encode_rgba_png,
)


ID='vn_unity_container:wee3-hd-large-bc3-tiles'
VARIANT='wee3-hd-2018-large-bc3-one-mip-tiles-v1'
UNITY='2018.4.0f1'
SIZE_SET={(4800,8000),(5104,7016),(5788,8184)}
CONFIG={'variant':VARIANT}
TILE=2048


def deny(code,message):
    raise GameAssetError(code,message)


def flip(data,width,height):
    step=width*4
    return b''.join(data[y*step:(y+1)*step] for y in range(height-1,-1,-1))


@dataclass(frozen=True)
class View:
    x:int
    y:int
    width:int
    height:int

    @property
    def identity(self):
        return f'mip-00-x{self.x:04d}-y{self.y:04d}'


def tile_ranges(layout,view):
    row_bytes=layout.width//4*16
    left=layout.pixel_offset+view.x//4*16
    native_top=(layout.height-view.y-view.height)//4
    for row in range(view.height//4):
        begin=left+(native_top+row)*row_bytes
        yield begin,begin+view.width//4*16


class LargeWEE3BC3:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    parallel_decode=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            deny('config','Select the exact WEE3 large BC3 variant')

    def decode(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=64*1024**2:
            deny('limit','WEE3 large BC3 object exceeds its exact byte budget')
        layout=describe(raw[:73728],UNITY,len(raw),allow_blocks=True)
        if (layout.stream_path or layout.native_format!=12 or layout.mip_count!=1
                or (layout.width,layout.height) not in SIZE_SET or layout.pixel_offset+layout.byte_count!=len(raw)):
            deny('geometry','Expected a reviewed single-mip WEE3 BC3 body projected inline')
        views=tuple(View(x,y,min(TILE,layout.width-x),min(TILE,layout.height-y))
                    for y in range(0,layout.height,TILE) for x in range(0,layout.width,TILE))
        frames=[]
        for view in views:
            native=b''.join(raw[start:end] for start,end in tile_ranges(layout,view))
            rgba=decode_bc3_rgba(native,view.width,view.height)
            png=encode_rgba_png(view.width,view.height,flip(rgba,view.width,view.height))
            frames.append(ImageFrame(view.identity,png,view.width,view.height,view))
        return ImageDocument(ID,raw,tuple(frames),(layout,views))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        try:
            targets=mapping(replacements,16)
        except ValueError as error:
            raise GameAssetError('mapping','Expected bounded WEE3 tiled replacements') from error
        if type(document) is not ImageDocument or document.codec_id!=ID:
            deny('snapshot','WEE3 large edits require a verified image document')
        baseline=self.decode(document.raw,config)
        if not same(baseline,document):
            deny('snapshot','WEE3 large image or tile state changed')
        frames={frame.frame_id:frame for frame in baseline.frames}
        if set(targets)-set(frames):
            deny('unknown_frame','WEE3 large edit selected an absent image tile')
        if not targets:
            return baseline.raw
        layout,_=baseline.state
        edited=bytearray(baseline.raw)
        requested={}
        for key,raw_png in targets.items():
            frame=frames[key]
            tile=frame.state
            width,height,pixels=decode_png_rgba(raw_png)
            if (width,height)!=(tile.width,tile.height):
                deny('geometry','WEE3 large edits retain exact tile dimensions')
            if decode_png_rgba(frame.png)[2]==pixels:
                continue
            ranges=tuple(tile_ranges(layout,tile))
            original=b''.join(baseline.raw[start:end] for start,end in ranges)
            body=encode_bc3_palette_indices(original,width,height,flip(pixels,width,height))
            offset=0
            for start,end in ranges:
                edited[start:end]=body[offset:offset+end-start]
                offset+=end-start
            assert offset==len(body)
            requested[key]=pixels
        if not requested:
            return baseline.raw
        result=bytes(edited)
        fresh=self.decode(result,config)
        for frame in fresh.frames:
            if frame.frame_id in requested:
                if decode_png_rgba(frame.png)[2]!=requested[frame.frame_id]:
                    deny('verification','WEE3 write did not reproduce requested tile pixels')
            elif frame.png!=frames[frame.frame_id].png:
                deny('verification','WEE3 write changed an unselected tile')
        return result
