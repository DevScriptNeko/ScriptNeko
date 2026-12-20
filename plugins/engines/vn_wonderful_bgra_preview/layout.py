# SPDX-License-Identifier: GPL-3.0-only
from struct import unpack_from
from .cbg1 import MAGIC, MAX_BYTES, MAX_PIXELS, _integer, fail as _fail

def layout(raw):
    if type(raw) is not bytes or not 180<=len(raw)<=MAX_BYTES or raw[:16]!=MAGIC or raw[46:48]!=b'\x02\0':
        _fail('variant','Choose a reviewed native CBG2 sprite.')
    width,height,bpp=unpack_from('<HHI',raw,16)
    cw,ch=(width+7)&-8,(height+7)&-8
    if bpp!=32 or not 0<width<=cw<=8192 or not 0<height<=ch<=8192 or cw*ch>MAX_PIXELS:
        _fail('limit','Sprite geometry is outside the admitted BGRA32 range.')
    offset=180
    for _ in range(192):
        _,offset=_integer(raw,offset)
    end=offset+(ch//8+1)*4
    if end>len(raw)-4:
        _fail('truncated','CBG2 sprite row index is truncated.')
    tail=unpack_from('<I',raw,end-4)[0]+180
    if not end<tail<=len(raw)-4:
        _fail('address','CBG2 sprite has an invalid alpha offset.')
    return width,height,cw,ch,tail
