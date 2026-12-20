# SPDX-License-Identifier: GPL-3.0-only
"""Read bounded 24-bit V2 streams while preserving coded padding and quantizers."""
from dataclasses import dataclass
from functools import reduce
from operator import xor
from struct import unpack_from

import numpy as np

from .cbg1 import MAGIC, MAX_BYTES, MAX_PIXELS, _integer, _represent, fail
from .wonderful_cbg2 import Bits, amplitude, spatial, tree


ZIGZAG = tuple(sorted(range(64),key=lambda index:(
    (index//8+index%8),index//8 if (index//8+index%8)%2 else index%8)))
YCC = np.array(((1.,0.,1.402),(1.,-.34414,-.71414),(1.,1.772,0.)))
BIAS = np.array((-178.956,135.95984,-226.316))


@dataclass(frozen=True)
class Stream:
    data: bytes
    width: int
    height: int
    rows: int
    channels: int
    columns: int
    offsets: tuple[int, ...]
    quantization: np.ndarray
    dc: tuple
    ac: tuple | None


def require(condition, message):
    if not condition:
        fail('variant',message)


def inspect(raw, *, depth=24):
    require(type(raw) is bytes and 180<=len(raw)<=MAX_BYTES and raw[:16]==MAGIC
            and raw[46:48]==b'\x02\0','Expected a bounded CBG2 frame')
    width,height,actual_depth = unpack_from('<HHI',raw,16)
    columns,rows = (width+7)//8,(height+7)//8
    require(0<width<=8192 and 0<height<=8192 and columns*rows*64<=MAX_PIXELS and actual_depth==depth and depth in (8,24),
            'Expected local CBG2 geometry within the coded image budget')
    intermediate,seed,length = unpack_from('<III',raw,32)
    require(intermediate==0 and length==132,'Unexpected CBG2 metadata')
    table = _represent(raw[48:180],seed,encode=False)
    require(sum(table)&255==raw[44] and reduce(xor,table,0)==raw[45]
            and all(table[:128]) and unpack_from('<I',table,128)[0]==180,
            'The CBG2 quantizer table failed its bounds or checksum')
    at = 180
    trees = []
    for count in (16,176):
        weights = []
        for _ in range(count):
            value,at = _integer(raw,at)
            weights.append(value)
        flat = count==176 and weights[0]>0 and not any(weights[1:])
        trees.append(None if flat else tree(weights))
    stop = at+4*(rows+1)
    require(stop<len(raw),'The CBG2 row offsets are truncated')
    points = unpack_from(f'<{rows+1}i',raw,at)
    offsets = tuple(int(value)+180 for value in points[:-1])+(len(raw),)
    skip = (columns+7)//8
    require(points[-1]==-1 and offsets[0] in (stop-4,stop) and offsets[0]+skip>=stop
            and all(a+skip<b<=len(raw) for a,b in zip(offsets,offsets[1:])),
            'The CBG2 rows or no-alpha sentinel do not match stock geometry')
    channels = 1 if depth==8 else 3
    quant = np.frombuffer(table[:128],np.uint8).reshape(2,1,8,8).astype(np.float32)[[0] if channels==1 else [0,1,1]]
    return Stream(raw,width,height,rows,channels,columns,offsets,quant,*trees)


def strip(stream,row):
    start,end = stream.offsets[row:row+2]
    count,position = _integer(stream.data,start+(stream.columns+7)//8)
    require(position<end and count==stream.columns*8*8*stream.channels,'The CBG2 coefficient row length differs from stock geometry')
    reader = Bits(stream.data[position:end])
    result = np.zeros((count//64,64),dtype=np.int16)
    dc = 0
    for block in result:
        dc += amplitude(reader,reader.symbol(stream.dc))
        require(-32768<=dc<=32767,'CBG2 differential coefficients overflowed')
        block[0] = dc
    reader.align()
    for block in result:
        rank = 1
        while rank<64 and (reader.position+7)//8<len(reader.raw):
            if stream.ac is None:
                require(reader.read(1)==0,'The sole CBG2 AC terminator requires a zero bit')
                break
            code = reader.symbol(stream.ac)
            if code==0:
                break
            if code==15:
                rank += 16
                require(rank<=64,'CBG2 coefficient run exceeds its block')
                continue
            rank += code&15
            require(rank<64,'CBG2 coefficient run exceeds its block')
            block[ZIGZAG[rank]] = amplitude(reader,code>>4)
            rank += 1
    # The last cached byte terminates the AC loop in the stock row decoder.
    if (reader.position+7)//8==len(reader.raw):
        reader.position=len(reader.raw)*8
    else:
        reader.align()
    require(not any(reader.raw[reader.position//8:]),'CBG2 row contains unconsumed nonzero data')
    return result,stream.data[start:position]


def coded_pixels(stream):
    require(stream.channels==3,'The colour conversion requires a BGR24 stream')
    width = stream.columns*8
    output = np.full((stream.rows*8,width,4),255,dtype=np.uint8)
    for row in range(stream.rows):
        values,_ = strip(stream,row)
        planes = spatial(values.reshape(3,stream.columns,8,8),stream.quantization)
        y,cb,cr = planes.transpose(0,2,1,3).reshape(3,8,width)
        red = y + np.float32(1.402)*cr - np.float32(178.956)
        green = y - np.float32(.34414)*cb - np.float32(.71414)*cr + np.float32(135.95984)
        blue = y + np.float32(1.772)*cb - np.float32(226.316)
        output[row*8:row*8+8,:,:3] = np.stack((red,green,blue),axis=-1).clip(0,255).astype(np.uint8)
    return output
