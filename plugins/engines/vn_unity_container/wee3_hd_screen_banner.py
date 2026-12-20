# SPDX-License-Identifier: GPL-3.0-only
"""Exact RGB8 shape for the loose WEE3 standalone resolution dialog banner."""
from collections.abc import Mapping
from io import BytesIO
from struct import unpack_from

from PIL import Image
from scriptneko.sdk import GameAssetError, RasterImageCodec, decode_png_rgba


ID='vn_unity_container:wee3-hd-screen-banner-rgb8'
SIGNATURE=b'\x89PNG\r\n\x1a\n'
SIZE=(467,181)


def parts(raw):
    if not raw.startswith(SIGNATURE):
        raise GameAssetError('variant','Expected the exact WEE3 standalone RGB8 PNG')
    result=[]
    offset=8
    while offset<len(raw):
        if offset+12>len(raw):
            raise GameAssetError('variant','Malformed native PNG chunk table')
        length,tag=unpack_from('>I4s',raw,offset)
        end=offset+length+12
        if end>len(raw):
            raise GameAssetError('variant','Native PNG chunk exceeds its source extent')
        result.append((tag,raw[offset:end]))
        offset=end
    return result


def native_header(raw):
    fixed=[chunk for name,chunk in parts(raw) if name!=b'IDAT']
    if (len(fixed)!=3 or [chunk[4:8] for chunk in fixed]!=[b'IHDR',b'pHYs',b'IEND']
            or len(fixed[0])!=25 or len(fixed[1])!=21
            or unpack_from('>IIBBBBB',fixed[0],8)!=(*SIZE,8,2,0,0,0)):
        raise GameAssetError('variant','Expected the exact RGB8 WEE3 banner with its physical density metadata')
    return fixed


class Wee3ScreenBanner(RasterImageCodec):
    def __init__(self):
        super().__init__(ID)

    @staticmethod
    def _config(config):
        if not isinstance(config,Mapping) or dict(config)!={'format':'png'}:
            raise GameAssetError('config','The WEE3 screen banner requires the native PNG format')
        return 'png'

    def decode(self,raw,config):
        document=super().decode(raw,config)
        native_header(raw)
        return document

    def encode(self,document,replacements,config):
        output=super().encode(document,replacements,config)
        if output==document.raw:
            return output
        header,density,ending=native_header(document.raw)
        width,height,pixels=decode_png_rgba(output)
        if (width,height)!=SIZE or pixels[3::4]!=b'\xff'*(width*height):
            raise GameAssetError('nonrepresentable','The native RGB8 WEE3 banner cannot hold transparency or geometry edits')
        generated=BytesIO()
        with Image.frombytes('RGBA',SIZE,pixels) as rgba,rgba.convert('RGB') as rgb:
            rgb.save(generated,format='PNG',compress_level=1)
        rebuilt=SIGNATURE+header+density+b''.join(chunk for name,chunk in parts(generated.getvalue()) if name==b'IDAT')+ending
        if decode_png_rgba(rebuilt)!=(width,height,pixels):
            raise GameAssetError('image','Native RGB8 WEE3 banner did not round-trip the edited pixels')
        return rebuilt
