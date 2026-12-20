# SPDX-License-Identifier: GPL-3.0-only
"""Edit BGR24 CBG2 through the host's approved native preview flow."""
from collections.abc import Mapping
from math import cos,pi,sqrt
from struct import pack

import numpy as np

from scriptneko.sdk import ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png
from .wonderful_cbg2 import butterfly,tree
from .wonderful_bgr24_stream import BIAS,YCC,ZIGZAG,coded_pixels,inspect,require,strip


CONFIG = {'variant':'wonderful-steam-cbg2-bgr24-edit-v1'}
INVERSE_BUTTERFLY = np.linalg.inv(butterfly(np.eye(8,dtype=np.float32),-1).astype(np.float64))
FACTORS = [1]+[sqrt(2)*cos(i*pi/16) for i in range(1,8)]
NORMALIZATION = np.outer(FACTORS,FACTORS)
NORMALIZATION[7,7] = .07612047
MAX_ERROR,MAX_MEAN = 32,12


def codes(count):
    nodes,root,_ = tree([1]*count)
    parents = [(root,'')]
    table = {}
    while parents:
        index,bits = parents.pop()
        node = nodes[index]
        if isinstance(node,int):
            table[node] = bits
        else:
            left,right = node
            parents.extend(((left,bits+'0'),(right,bits+'1')))
    return table


DC,AC = codes(16),codes(176)


def packed(bits,forward_pad=0):
    aligned = ''.join(bits)
    aligned += '0' * ((-len(aligned))%8+forward_pad)
    return int(aligned,2).to_bytes(len(aligned)//8,'big')


def amplitude_bits(number,width):
    if not width:
        return ''
    return format(number if number>=0 else number+(1<<width)-1,f'0{width}b')


def coded_strip(matrix):
    dc,ac = [],[]
    previous = 0
    for block in matrix:
        value = int(block[0])
        delta = value-previous
        previous = value
        width = abs(delta).bit_length()
        require(width in DC,'Edited CBG2 differential colours exceed the supported coding range')
        dc.extend((DC[width],amplitude_bits(delta,width)))
        skipped = 0
        for index in ZIGZAG[1:]:
            value = int(block[index])
            if value==0:
                skipped += 1
                continue
            while skipped>=16:
                skipped -= 16
                ac.append(AC[15])
            width = abs(value).bit_length()
            symbol = (width<<4)|skipped
            require(symbol in AC,'Edited CBG2 colours exceed the supported coefficient alphabet')
            ac.extend((AC[symbol],amplitude_bits(value,width)))
            skipped = 0
        if skipped:
            ac.append(AC[0])
    return packed(dc)+packed(ac,8)


def encode_blocks(stream,desired,row_mask):
    channel_offsets = np.arange(3)*stream.columns
    quant = stream.quantization.reshape(3,8,8)*NORMALIZATION
    rows,starts = [],[]
    offset = 192+4*(stream.rows+1)
    for row in range(stream.rows):
        coefficients,framing = strip(stream,row)
        for column in np.flatnonzero(row_mask[row]):
            region = desired[row*8:row*8+8,column*8:column*8+8]
            planes = np.linalg.solve(YCC,(region.reshape(-1,3)-BIAS).T).T.reshape(8,8,3).transpose(2,0,1)
            clean = INVERSE_BUTTERFLY.T@((planes-128+.45)*8)@INVERSE_BUTTERFLY
            adjusted = np.rint(clean/quant).reshape(3,64).astype(np.int32)
            require(np.abs(adjusted).max()<=32767,'Edited CBG2 colours exceed the native coefficient range')
            coefficients[channel_offsets+column] = adjusted
        block = framing+coded_strip(coefficients)
        starts.append(offset)
        rows.append(block)
        offset += len(block)
    return stream.data[:180]+b'\x01'*192+pack(f'<{stream.rows+1}i',*starts,-1)+b''.join(rows)


class Bgr24Editor:
    api_version,version,can_write,parallel_decode = 1,'1.0.0',True,True
    codec_id = 'vn_bgi:wonderful-cbg2-bgr24-edit'

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'Select the exact Wonderful CBG2 BGR24 route')

    def decode(self,raw,config):
        self.validate_config(config)
        stream = inspect(raw)
        pixels = coded_pixels(stream)[:stream.height,:stream.width].tobytes()
        frame = ImageFrame('image',encode_rgba_png(stream.width,stream.height,pixels),stream.width,stream.height)
        return ImageDocument(self.codec_id,raw,(frame,))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id==self.codec_id
                and isinstance(replacements,Mapping) and set(replacements)<={'image'},'Invalid CBG2 raster edit')
        if not replacements:
            return document.raw
        stream = inspect(document.raw)
        width,height,png = decode_png_rgba(replacements['image'])
        require((width,height)==(stream.width,stream.height),'CBG2 replacement must keep the visible dimensions')
        target = np.frombuffer(png,np.uint8).reshape(height,width,4)
        require(np.all(target[:,:,3]==255),'The original BGR24 frame has no alpha channel')
        stock = coded_pixels(stream)
        visible = np.zeros(stock.shape[:2],dtype=bool)
        visible[:height,:width] = True
        edits = np.zeros_like(visible)
        edits[:height,:width] = np.any(stock[:height,:width,:3]!=target[:,:,:3],axis=2)
        if not edits.any():
            return document.raw
        changed = edits.reshape(stream.rows,8,stream.columns,8).any(axis=(1,3))
        selected = np.repeat(np.repeat(changed,8,axis=0),8,axis=1)&visible
        desired = stock[:,:,:3].copy()
        desired[:height,:width] = target[:,:,:3]
        replacement = encode_blocks(stream,desired,changed)
        native = coded_pixels(inspect(replacement))
        require(native.shape==stock.shape and np.array_equal(native[~selected],stock[~selected]),
                'Reopened CBG2 pixels changed outside the selected blocks or inside native padding')
        errors = np.abs(native[selected,:3].astype(np.int16)-desired[selected])
        require(errors.max()<=MAX_ERROR and errors.mean()<=MAX_MEAN,
                'Original CBG2 quantization exceeds the admitted colour error')
        return replacement
