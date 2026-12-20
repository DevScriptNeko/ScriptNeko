# SPDX-License-Identifier: GPL-3.0-only
"""Evenicle map QNT2 planes and exact RGB PNG metadata."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import struct
import zlib

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from . import qnt2


IMAGE_ID = 'vn_alicesoft_system4:evenicle-map-raster'
IMAGE_CONFIG = {'variant': 'evenicle-map-qnt2-opaque-or-alpha-rgb-png'}
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
FRAME = 'map'


def portable_qnt(raw):
    if not 68 < len(raw) <= qnt2.LIMIT or not raw.startswith(b'QNT\0\x02\0\0\0'):
        raise GameAssetError('variant', 'Expected bounded Evenicle map QNT2')
    head, _, _, width,height,depth,_,color,alpha = struct.unpack_from('<9I',raw,8)
    if (head != 68 or depth != 24 or not color or head+color+alpha != len(raw)
            or not 1<=width<=1024 or not 1<=height<=1024):
        raise GameAssetError('geometry', 'Evenicle QNT2 map dimensions or planes changed')
    if alpha:
        return raw,False
    # The stock image has no alpha plane. In a portable RGBA view only, an opaque
    # initial sample and zero predictor differences produce alpha 255 everywhere.
    synthetic = zlib.compress(b'\xff'+bytes(((width+1)&~1)*height-1))
    return raw[:40]+struct.pack('<I',len(synthetic))+raw[44:]+synthetic,True


def qnt_pixels(raw):
    portable,opaque = portable_qnt(raw)
    canvas = qnt2.decode(portable)
    if opaque and canvas.rgba[3::4]!=b'\xff'*(canvas.width*canvas.height):
        raise GameAssetError('pixels', 'Generated Evenicle map opacity is inconsistent')
    return canvas.width,canvas.height,canvas.rgba


def qnt_patch(raw,rgba):
    portable,opaque = portable_qnt(raw)
    canvas = qnt2.decode(portable)
    if rgba==canvas.rgba:
        return raw
    if opaque and rgba[3::4]!=b'\xff'*(canvas.width*canvas.height):
        raise GameAssetError('alpha', 'The original Evenicle map has no alpha plane')
    if opaque:
        # Validating the synthetic plane before stripping it keeps the original
        # on-disk family opaque even when its RGB bytes have been edited.
        candidate=qnt2.rebuild(portable,canvas,rgba)
        rgb_size, = struct.unpack_from('<I',candidate,36)
        return candidate[:40]+bytes(4)+candidate[44:68+rgb_size]
    return qnt2.rebuild(raw,canvas,rgba)


def png_chunks(raw):
    if not raw.startswith(PNG_MAGIC) or len(raw)>qnt2.LIMIT:
        raise GameAssetError('variant', 'Expected a bounded Evenicle map PNG')
    chunks = []
    pos = 8
    while pos+12 <= len(raw):
        length,kind = struct.unpack_from('>I4s',raw,pos)
        end = pos+12+length
        if end>len(raw) or zlib.crc32(raw[pos+4:end-4])!=int.from_bytes(raw[end-4:end],'big'):
            raise GameAssetError('integrity', 'Invalid Evenicle map PNG chunk bounds or CRC')
        chunks.append((kind,raw[pos:end]))
        pos=end
    if pos!=len(raw) or not chunks or chunks[-1][0]!=b'IEND':
        raise GameAssetError('layout', 'Invalid Evenicle map PNG chunk layout')
    return chunks


def png_pixels(raw):
    chunks=png_chunks(raw)
    if tuple(t for t,_ in chunks)!=(b'IHDR',b'pHYs',b'iCCP',b'cHRM',b'IDAT',b'IEND') or len(chunks[0][1])!=25:
        raise GameAssetError('layout', 'Unexpected Evenicle map PNG metadata')
    width,height,depth,kind,compression,filtering,interlace=struct.unpack_from('>IIBBBBB',chunks[0][1],8)
    if not 1<=width<=1024 or not 1<=height<=1024 or (depth,kind,compression,filtering,interlace)!=(8,2,0,0,0):
        raise GameAssetError('geometry', 'Expected a noninterlaced native Evenicle RGB PNG')
    decoded=decode_png_rgba(raw)
    if decoded[:2]!=(width,height):
        raise GameAssetError('geometry', 'Decoded Evenicle map dimensions differ from its header')
    return decoded


def png_patch(raw,width,height,rgba):
    data = png_chunks(raw)
    if rgba[3::4]!=b'\xff'*(width*height):
        raise GameAssetError('alpha', 'The original Evenicle PNG has no alpha plane')
    view=Image.frombytes('RGBA',(width,height),rgba).convert('RGB')
    with BytesIO() as output:
        view.save(output,format='PNG')
        new=png_chunks(output.getvalue())
    if data[0]!=new[0] or new[-1][0]!=b'IEND':
        raise GameAssetError('geometry', 'Evenicle PNG edit changed native header or dimensions')
    compressed=b''.join(chunk[8:-4] for kind,chunk in new if kind==b'IDAT')
    prefix=b'IDAT'+compressed
    chunk=struct.pack('>I',len(compressed))+prefix+struct.pack('>I',zlib.crc32(prefix))
    return PNG_MAGIC+b''.join(raw_chunk for kind,raw_chunk in data[:-2])+chunk+data[-1][1]


class EvenicleMapRaster:
    api_version=1
    codec_id=IMAGE_ID
    version='1.0.0'
    can_write=True
    parallel_decode=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=IMAGE_CONFIG:
            raise GameAssetError('config', 'Select the explicit Evenicle map raster variant')

    def decode(self,raw,config):
        self.validate_config(config)
        width,height,rgba=png_pixels(raw) if raw.startswith(PNG_MAGIC) else qnt_pixels(raw)
        frame=ImageFrame(FRAME,encode_rgba_png(width,height,rgba),width,height)
        return ImageDocument(self.codec_id,raw,(frame,),state=sha256(raw).digest())

    def encode(self,document,replacements,config):
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping) or set(replacements)-{FRAME}:
            raise GameAssetError('snapshot', 'Expected one known Evenicle map image')
        raw=document.raw
        if self.decode(raw,config)!=document or document.state!=sha256(raw).digest():
            raise GameAssetError('snapshot', 'Evenicle map image snapshot changed')
        if not replacements:
            return raw
        is_png=raw.startswith(PNG_MAGIC)
        original=png_pixels(raw) if is_png else qnt_pixels(raw)
        width,height,rgba=decode_png_rgba(replacements[FRAME])
        if original[:2]!=(width,height):
            raise GameAssetError('geometry', 'Evenicle map replacements preserve canvas dimensions')
        if original[2]==rgba:
            return raw
        updated=png_patch(raw,width,height,rgba) if is_png else qnt_patch(raw,rgba)
        fresh=png_pixels(updated) if is_png else qnt_pixels(updated)
        if fresh!=(width,height,rgba):
            raise GameAssetError('integrity', 'Fresh Evenicle map pixels differ after export')
        return updated
