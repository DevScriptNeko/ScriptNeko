# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded ZTD bitmap font views, leaving character metrics untouched."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import iter_unpack, pack
from zlib import compressobj,crc32,decompressobj,error as ZlibError

from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png


CODEC = 'vn_zero_escape_cfsi:bft-bitmap'
CONFIG = {'variant':'ztd-windows-gzip-bf-stock-glyph-plane-v1'}
COLUMNS, GLYPHS_PER_PAGE = 16,512
MAX_LENGTH = 8*1024**2


def fail(message):
    raise GameAssetError('bft_layout',message)


@dataclass(frozen=True)
class Layout:
    raw: bytes
    width: int
    height: int
    depth: int
    glyph_widths: tuple[int,...]
    stride: int
    plane_start: int
    plane_end: int


def inspect(stock):
    if type(stock) is not bytes or not 27<=len(stock)<=MAX_LENGTH or stock[4:8]!=b'\x1f\x8b\x08\x00':
        fail('Expected a bounded single gzip bitmap font member')
    expanded = int.from_bytes(stock[:4],'little')
    if not 64<=expanded<=MAX_LENGTH:
        fail('Bitmap font exceeds its expanded byte budget')
    decoder = decompressobj(31)
    try:
        raw = decoder.decompress(stock[4:],expanded+1)
    except ZlibError as error:
        raise GameAssetError('bft_layout','Invalid compressed bitmap font') from error
    if len(raw)!=expanded or not decoder.eof or decoder.unused_data or raw[:2]!=b'BF':
        fail('Invalid bitmap font compressed member')
    width,height,depth = raw[2],raw[3],raw[11]
    glyphs = int.from_bytes(raw[12:16],'little')
    plane_start = 16+12*glyphs
    if not (1<=width<=64 and 1<=height<=64 and depth in (1,4) and 2<=glyphs<=8000 and plane_start<=expanded):
        fail('Unsupported bitmap font extent or sample layout')
    entries = tuple(iter_unpack('<H5B3sH',raw[16:plane_start]))
    chars = [row[0] for row in entries]
    bits_at = [(row[-1]&31)<<24|int.from_bytes(row[-2],'little') for row in entries]
    cell_bytes = ((width*height*depth+31)//32)*4
    stride = bits_at[-1]//(32*(glyphs-1))
    plane_end = plane_start + glyphs*stride
    if (chars!=sorted(set(chars)) or any(row[-1]>>5!=cell_bytes or row[5]>width for row in entries)
            or not cell_bytes<=stride<=cell_bytes+4 or plane_end>expanded
            or any(not 0<=start-order*stride*32<=63 for order,start in enumerate(bits_at))):
        fail('Unverified bitmap font glyph order or packed cell extents')
    return Layout(raw,width,height,depth,tuple(row[5] for row in entries),stride,plane_start,plane_end)


def numpy_backend():
    try:
        import numpy
    except ImportError as error:
        raise GameAssetError('dependency','The bitmap font codec requires NumPy') from error
    return numpy


def packed_pixels(cells,depth,np):
    if depth==1:
        return np.unpackbits(cells,axis=1,bitorder='big')
    return np.stack((cells>>4,cells&15),axis=-1).reshape(len(cells),-1)


def frame(layout,pixels,number,np):
    width,height = layout.width,layout.height
    viewing = (len(pixels)+COLUMNS-1)//COLUMNS
    padded = np.zeros((viewing*COLUMNS,height,width),dtype=np.uint8)
    padded[:len(pixels)] = pixels.reshape(len(pixels),height,width)
    sheet = padded.reshape(viewing,COLUMNS,height,width).transpose(0,2,1,3).reshape(viewing*height,COLUMNS*width)
    rgba = np.full(sheet.shape+(4,),255,dtype=np.uint8)
    rgba[:,:,:3] = (sheet*(255//((1<<layout.depth)-1)))[:,:,None]
    return ImageFrame(f'glyph-page-{number:02d}',encode_rgba_png(COLUMNS*width,viewing*height,rgba.tobytes()),
                      COLUMNS*width,viewing*height)


class ZtdBftBitmap:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('Select the qualified Windows BF bitmap font layout')

    def decode(self,stock,config):
        self.validate_config(config)
        np = numpy_backend()
        layout = inspect(stock)
        cells = np.frombuffer(layout.raw[layout.plane_start:layout.plane_end],dtype=np.uint8).reshape(-1,layout.stride)
        pixels = packed_pixels(cells,layout.depth,np)[:,:layout.width*layout.height]
        for offset in range(0,len(pixels),GLYPHS_PER_PAGE):
            verify_widths(layout,pixels[offset:offset+GLYPHS_PER_PAGE],offset,np)
        pages = tuple(frame(layout,pixels[start:start+GLYPHS_PER_PAGE],number,np)
                      for number,start in enumerate(range(0,len(pixels),GLYPHS_PER_PAGE)))
        return ImageDocument(CODEC,stock,pages)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=CODEC or not isinstance(replacements,Mapping):
            fail('Expected an original bitmap font document and its replacement pages')
        original = self.decode(document.raw,config)
        ids = {view.frame_id for view in original.frames}
        if original!=document or set(replacements)-ids:
            fail('Bitmap font document or page identity changed')
        if not replacements:
            return original.raw
        layout = inspect(original.raw)
        np = numpy_backend()
        width,height = layout.width,layout.height
        stride = layout.stride
        cells = np.frombuffer(layout.raw[layout.plane_start:layout.plane_end],dtype=np.uint8).reshape(-1,stride)
        packed = packed_pixels(cells,layout.depth,np)
        step = 255//((1<<layout.depth)-1)
        for number,view in enumerate(original.frames):
            if view.frame_id not in replacements or view.png==replacements[view.frame_id]:
                continue
            expected_w,expected_h,pixels = decode_png_rgba(replacements[view.frame_id])
            if (expected_w,expected_h)!=(view.width,view.height):
                fail('Bitmap font page dimensions must remain exact')
            rgba = np.frombuffer(pixels,dtype=np.uint8).reshape(expected_h,expected_w,4)
            gray = rgba[:,:,0]
            if np.any((rgba[:,:,3]!=255)|(gray%step!=0)) or np.any(rgba[:,:,1:3]!=gray[:,:,None]):
                fail('Bitmap font pages require opaque grayscale in their exact native sample range')
            view_cells = (gray//step).reshape(-1,height,COLUMNS,width).transpose(0,2,1,3).reshape(-1,width*height)
            first = number*GLYPHS_PER_PAGE
            count = min(GLYPHS_PER_PAGE,len(cells)-first)
            if np.any(view_cells[count:]):
                fail('Blank page cells do not correspond to native glyphs')
            verify_widths(layout,view_cells[:count],first,np)
            packed[first:first+count,:width*height] = view_cells[:count]
        if layout.depth==1:
            payload = np.packbits(packed,axis=1,bitorder='big').tobytes()
        else:
            payload = ((packed[:,::2]<<4)|packed[:,1::2]).tobytes()
        edited = layout.raw[:layout.plane_start]+payload+layout.raw[layout.plane_end:]
        if edited==layout.raw:
            return original.raw
        compressor = compressobj(9,wbits=-15)
        return original.raw[:14]+compressor.compress(edited)+compressor.flush()+pack('<II',crc32(edited),len(edited))


def verify_widths(layout,pixels,first,np):
    width,height = layout.width,layout.height
    right = np.arange(width)
    limits = np.asarray(layout.glyph_widths[first:first+len(pixels)])
    if np.any(pixels.reshape(-1,height,width).any(axis=1)&(right[None,:]>=limits[:,None])):
        fail('Edited pixels fall outside the native glyph width')
