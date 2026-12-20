# SPDX-License-Identifier: GPL-3.0-only
"""Restrict native CBG2 RGB writes to complete opaque source blocks."""
from collections.abc import Mapping
from hashlib import sha256
import re

import numpy as np
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


from dataclasses import dataclass
from struct import pack, unpack_from
from .cbg1 import _integer, _represent, fail
from .layout import layout
from .stock_admission import APPROVED, STOCK
from .wonderful_cbg2 import Bits, amplitude, native, tree
from .colour_math import BIAS, YCC, ZIGZAG, INVERSE_BUTTERFLY, NORMALIZATION, coded_strip


MAX_ERROR=32
MAX_MEAN=12


def replacement_blocks(target,quantization):
    planes=np.linalg.solve(YCC,(target.reshape(-1,3)-BIAS).T).T.reshape(8,8,3).transpose(2,0,1)
    values=INVERSE_BUTTERFLY.T@((planes-128+.45)*8)@INVERSE_BUTTERFLY
    rounded=np.rint(values/(NORMALIZATION*quantization)).astype(np.int32)
    need(np.abs(rounded).max()<=32767,'Edited BGRA32 coefficients exceed their native range')
    return rounded.reshape(3,64)


@dataclass(frozen=True)
class Sprite:
    raw: bytes
    width: int
    height: int
    columns: int
    rows: int
    offsets: tuple[int, ...]
    quantization: np.ndarray
    dc: tuple
    ac: tuple


def need(condition,message):
    if not condition:
        fail('variant',message)


def inspect(raw):
    w,h,cw,ch,tail=layout(raw)
    at=180
    tables=[]
    for count in (16,176):
        weights=[]
        for _ in range(count):
            weight,at=_integer(raw,at)
            weights.append(weight)
        tables.append(tree(weights,singleton_ac=True))
    rows,columns=ch//8,cw//8
    end=at+4*(rows+1)
    offsets=tuple(value+180 for value in unpack_from(f'<{rows+1}I',raw,at))
    skip=(columns+7)//8
    need(offsets[0]==end and offsets[-1]==tail and all(a+skip<b for a,b in zip(offsets,offsets[1:])),
         'CBG2 rows fall outside their exact native boundaries')
    encoded=_represent(raw[48:180],unpack_from('<I',raw,36)[0],encode=False)
    quant=np.frombuffer(encoded[:128],np.uint8).reshape(2,8,8)[[0,1,1]]
    return Sprite(raw,w,h,columns,rows,offsets,quant,*tables)


def strip(source,row):
    start,stop=source.offsets[row:row+2]
    length,position=_integer(source.raw,start+(source.columns+7)//8)
    need(position<stop and length==source.columns*3*64,'Unexpected BGRA32 row extent')
    native_body=source.raw[position:stop]
    lookahead=source.raw[stop:stop+1] if row==source.rows-1 else b''
    reader=Bits(native_body+lookahead)
    coefficients=np.zeros((length//64,64),dtype=np.int16)
    value=0
    for block in coefficients:
        value+=amplitude(reader,reader.symbol(source.dc))
        need(-32768<=value<=32767,'CBG2 DC coefficient exceeds int16')
        block[0]=value
    reader.align()
    for block in coefficients:
        rank=1
        while rank<64 and (reader.position+7)//8<len(reader.raw):
            code=reader.symbol(source.ac)
            if code==0:
                break
            if code==15:
                rank+=16
                need(rank<=64,'CBG2 zero run overruns its coefficient block')
                continue
            rank+=code&15
            need(rank<64,'CBG2 coefficient overruns its block')
            block[ZIGZAG[rank]]=amplitude(reader,code>>4)
            rank+=1
    need(reader.position<=len(native_body)*8,'CBG2 color data consumed the alpha lookahead')
    if (reader.position+7)//8<len(reader.raw):
        reader.align()
    else:
        reader.position=len(reader.raw)*8
    need(not any(native_body[reader.position//8:]),'Unexpected bytes after the CBG2 AC sequence')
    return coefficients,source.raw[start:position]


def recode(source,requested):
    """Recode complete native rows with one deterministic Huffman alphabet."""
    changed={}
    for (column,row),target in requested.items():
        need(0<=column<source.columns and 0<=row<source.rows and target.shape==(8,8,3),'Invalid CBG2 block request')
        changed.setdefault(row,[]).append((column,replacement_blocks(target,source.quantization)))
    sections=[]
    offsets=[]
    at=192+4*(source.rows+1)
    channel_offsets=np.arange(3)*source.columns
    for row in range(source.rows):
        coefficients,header=strip(source,row)
        for column,replacement in changed.get(row,()):
            coefficients[channel_offsets+column]=replacement
        block=header+coded_strip(coefficients)
        offsets.append(at)
        at+=len(block)
        sections.append(block)
    return source.raw[:180]+b'\x01'*192+pack(f'<{source.rows+1}I',*offsets,at)+b''.join(sections)+source.raw[source.offsets[-1]:]


def coded(raw):
    width,height,body=native(raw,padded=True,singleton_ac=True)
    return np.frombuffer(body,np.uint8).reshape(height,width,4)


def region_mask(source,requested):
    mask=np.zeros((source.rows*8,source.columns*8),dtype=bool)
    for column,row in requested:
        need((column+1)*8<=source.width and (row+1)*8<=source.height,
             'The requested color block intersects coded padding')
        mask[row*8:row*8+8,column*8:column*8+8]=True
    return mask


def rewrite(raw,requested,max_error=MAX_ERROR,max_mean=MAX_MEAN):
    source=inspect(raw)
    stock=coded(raw)
    mask=region_mask(source,requested)
    need(bool(requested) and bool(np.all(stock[:,:,3][mask]==255)),
         'A BGRA32 color block must be fully opaque in the original')
    revised=recode(source,requested)
    after=inspect(revised)
    actual=coded(revised)
    need(actual.shape==stock.shape and np.array_equal(actual[~mask],stock[~mask])
         and np.array_equal(actual[:,:,3],stock[:,:,3])
         and revised[after.offsets[-1]:]==raw[source.offsets[-1]:]
         and revised[:180]==raw[:180],'Native CBG2 write changed padding, alpha, or untouched pixels')
    residuals=[]
    for (x,y),goal in requested.items():
        area=actual[y*8:y*8+8,x*8:x*8+8,:3]
        residuals.append(np.abs(area.astype(np.int16)-goal))
    error=np.stack(residuals)
    need(error.max()<=max_error and error.mean()<=max_mean,'Stock quantization exceeds the approved color error')
    return revised,actual,int(error.max()),float(error.mean())

PREVIEW_ID='vn_wonderful_bgra_preview:opaque-bgra32-rgb'
PREVIEW_VARIANT='wonderful-steam-opaque-bgra32-preview-v1'


class OpaqueBgraPreview:
    api_version=1
    version='1.0.0'
    can_write=True
    parallel_decode=True
    codec_id=PREVIEW_ID

    @staticmethod
    def validate_config(config):
        pins=set()
        need(isinstance(config,Mapping) and set(config)=={'variant',*pins}
             and config['variant']==PREVIEW_VARIANT and all(
                type(config[key]) is str and re.fullmatch(r'[0-9a-f]{64}',config[key]) for key in pins),
             'Select a qualified opaque BGRA32 source frame')

    def decode(self,raw,config):
        self.validate_config(config)
        w,h,_,_,tail=layout(raw)
        witness=sha256(sha256(raw[:180]).digest()+sha256(raw[tail:]).digest()).hexdigest()
        need(witness in APPROVED,
             'The native BGRA32 geometry, quantizers or alpha stream differs')
        native_pixels=coded(raw)[:h,:w].tobytes()
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',encode_rgba_png(w,h,native_pixels),w,h),))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        need(type(document) is ImageDocument and document.codec_id==self.codec_id
             and isinstance(replacements,Mapping) and set(replacements)<={'image'}
             and sha256(document.raw).hexdigest() in STOCK,
             'The preview must be generated from the exact original BGRA32 image')
        if not replacements:
            return document.raw
        raw=document.raw
        width,height,_,_,_=layout(raw)
        w,h,replacement=decode_png_rgba(replacements['image'])
        need((w,h)==(width,height),'A native BGRA32 edit cannot resize the image')
        target=np.frombuffer(replacement,np.uint8).reshape(h,w,4)
        original=coded(raw)[:h,:w]
        need(np.array_equal(original[:,:,3],target[:,:,3]),'Use the transparency recipe to edit alpha')
        changed=np.any(original[:,:,:3]!=target[:,:,:3],axis=2)
        if not changed.any():
            return raw
        columns,rows=(w+7)//8,(h+7)//8
        padded=np.zeros((rows*8,columns*8),dtype=bool)
        padded[:h,:w]=changed
        cells=padded.reshape(rows,8,columns,8).any(axis=(1,3))
        requests={(int(x),int(y)):target[y*8:y*8+8,x*8:x*8+8,:3] for y,x in np.argwhere(cells)}
        need(all(region.shape==(8,8,3) for region in requests.values()),
             'An edited BGRA32 color block crosses the original right or bottom edge')
        prepared,_,_,_=rewrite(raw,requests)
        return prepared
