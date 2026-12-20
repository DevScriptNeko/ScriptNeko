# SPDX-License-Identifier: GPL-3.0-only
"""Exact unsigned Tokyo Babel PE resource recoding without code or layout changes."""

from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive,checksum
from scriptneko.game_assets.raster import _png_chunks
from scriptneko.game_patches.tokyo_pe_author import icon_read
from scriptneko.sdk import GameAssetError,decode_png_rgba


CARRIER = 'tokyobabel.exe'
SOURCE_SIZE = 482304
STOCK = 'ee8a74d9b31a049ca4e4941db97ba60449ae6dd986428a0afbccfcf8cde3806a'
MASKED_STOCK = '1563624cee94aa2ee4ce67287df5d6c30d99ac792b08962edf545017738cb1d3'
CHECKSUM = 344
PNG = ('ICON/108/0',430464,34399,256)
DIB = ('ICON/109/0',464864,7336,48)
SLOTS = PNG,DIB
DIB_HEADER_END = 40
DIB_PIXELS_END = DIB_HEADER_END + DIB[3]*DIB[3]*3
DIB_HEADER_SHA256 = '81222cd996b63118d88459f1a068bef99def9a1c5a9b4d380e00622a5803d05f'
DIB_MASK_SHA256 = 'ea22f4602da3e5610fc104ed10a6fe53b3061c28352f8b5ee52c3554142b0dfa'
PAD = b'snPd'
IHDR = bytes.fromhex('00000100000001000806000000')
WRITABLE = ((CHECKSUM,4),(PNG[1],PNG[2]),(DIB[1]+DIB_HEADER_END,DIB_PIXELS_END-DIB_HEADER_END))


def require(ok,code,message):
    if not ok:
        raise GameAssetError(code,message)


def png_pixels(raw):
    require(type(raw) is bytes and len(raw)==PNG[2],'geometry','Keep the exact Tokyo Babel 256px resource extent')
    width,height,_,chunks,tail = _png_chunks(raw)
    require((width,height)==(256,256) and not tail and chunks[0][:2]==(b'IHDR',IHDR)
            and chunks[-1][:2]==(b'IEND',b''),'metadata','Tokyo Babel PNG dimensions or control structure differ')
    data = chunks[1:-1]
    if data and data[-1][0]==PAD:
        require(not any(data[-1][1]),'metadata','Tokyo Babel PNG padding must contain only zero bytes')
        data = data[:-1]
    require(data and all(kind==b'IDAT' for kind,_,_ in data),'metadata','Only PNG image data and canonical padding are allowed')
    w,h,pixels = decode_png_rgba(raw)
    require((w,h)==(width,height) and pixels[3::4]==b'\xff'*(width*height),'alpha',
            'Keep the original opaque Tokyo Babel 256px icon alpha')
    return pixels


def dib_pixels(raw):
    require(type(raw) is bytes and len(raw)==DIB[2],'geometry','Keep the exact Tokyo Babel 48px icon extent')
    header,width,doubled,planes,depth,compression,_,_,_,colors,_ = unpack_from('<IiiHHIIiiII',raw)
    require((header,width,doubled,planes,depth,compression,colors)==(40,48,96,1,24,0,0),
            'metadata','Expected the verified Tokyo Babel RGB24 DIB structure')
    require(sha256(raw[:DIB_HEADER_END]).hexdigest()==DIB_HEADER_SHA256,'metadata','Keep the stock Tokyo Babel DIB header')
    require(sha256(raw[DIB_PIXELS_END:]).hexdigest()==DIB_MASK_SHA256,'alpha','Keep the stock Tokyo Babel AND mask and padding')
    pixels = icon_read(raw,48,24)
    require(pixels[3::4]==b'\xff'*(48*48),'alpha','Keep the original opaque Tokyo Babel 48px icon alpha')
    return pixels


def pe_layout(raw):
    require(type(raw) is bytes and len(raw)==SOURCE_SIZE,'geometry','Choose the exact unsigned Tokyo Babel launcher')
    parsed = PEPictureArchive().parse(raw)
    admitted = tuple((name,offset,count) for name,offset,count,_ in parsed.members if name in {PNG[0],DIB[0]})
    require(parsed.checksum_field==CHECKSUM and admitted==tuple(slot[:3] for slot in SLOTS),
            'lineage','The Tokyo Babel resource directory layout is different')
    normalized = bytearray(raw)
    for position,length in WRITABLE:
        normalized[position:position+length] = bytes(length)
    require(sha256(normalized).hexdigest()==MASKED_STOCK,'lineage',
            'Tokyo Babel code, icon group, DIB control fields or sibling resources changed')
    require(parsed.digest.hex()==STOCK or unpack_from('<I',raw,CHECKSUM)[0]==checksum(raw,CHECKSUM),
            'checksum','The edited Tokyo Babel launcher PE checksum differs')
    png_pixels(raw[PNG[1]:PNG[1]+PNG[2]])
    dib_pixels(raw[DIB[1]:DIB[1]+DIB[2]])
    return parsed
