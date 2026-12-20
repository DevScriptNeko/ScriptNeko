# SPDX-License-Identifier: GPL-3.0-only
"""Edit grayscale CBG2 masks after the operator approves a native preview."""

from collections.abc import Mapping
from struct import pack

import numpy as np

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .wonderful_bgr24_image import INVERSE_BUTTERFLY, NORMALIZATION, MAX_ERROR, MAX_MEAN, coded_strip
from .wonderful_bgr24_stream import inspect, require, spatial, strip


CONFIG = {'variant':'wonderful-steam-cbg2-gray8-edit-v1'}


def pixels(stream):
    width = stream.columns*8
    output = np.empty((stream.rows*8,width),np.uint8)
    for row in range(stream.rows):
        coefficients,_ = strip(stream,row)
        decoded = spatial(coefficients.reshape(stream.columns,8,8),stream.quantization[0])
        output[row*8:row*8+8] = decoded.transpose(1,0,2).reshape(8,width).astype(np.uint8)
    return output


def rebuild(stream, desired, changed):
    offset = 192+4*(stream.rows+1)
    starts,rows = [],[]
    quantization = stream.quantization[0]*NORMALIZATION
    transform = INVERSE_BUTTERFLY
    for row in range(stream.rows):
        coefficients,framing = strip(stream,row)
        for col in np.flatnonzero(changed[row]):
            region = desired[row*8:row*8+8,col*8:col*8+8].astype(np.float64)
            spatial_coefficients = transform.T@((region-128+.45)*8)@transform
            values = np.rint(spatial_coefficients/quantization).reshape(64)
            require(np.abs(values).max()<=32767,'Edited grayscale exceeds the native coefficient range')
            coefficients[col] = values
        encoded = framing+coded_strip(coefficients)
        starts.append(offset)
        rows.append(encoded)
        offset += len(encoded)
    return stream.data[:180]+b'\x01'*192+pack(f'<{stream.rows+1}i',*starts,-1)+b''.join(rows)


class Gray8Editor:
    api_version,version,can_write,parallel_decode = 1,'1.0.0',True,True
    codec_id = 'vn_bgi:wonderful-cbg2-gray8-edit'

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'Select the exact CBG2 Gray8 route')

    def decode(self,raw,config):
        self.validate_config(config)
        stream = inspect(raw,depth=8)
        gray = pixels(stream)[:stream.height,:stream.width]
        rgba = np.full((stream.height,stream.width,4),255,np.uint8)
        rgba[:,:,:3] = gray[:,:,None]
        png = encode_rgba_png(stream.width,stream.height,rgba.tobytes())
        return ImageDocument(self.codec_id,raw,(ImageFrame('image',png,stream.width,stream.height),))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id==self.codec_id
                and isinstance(replacements,Mapping) and set(replacements)<={'image'},'Invalid Gray8 raster edit')
        if not replacements:
            return document.raw
        stream = inspect(document.raw,depth=8)
        width,height,png = decode_png_rgba(replacements['image'])
        require((width,height)==(stream.width,stream.height),'Gray8 replacement must keep the visible dimensions')
        incoming = np.frombuffer(png,np.uint8).reshape(height,width,4)
        gray = incoming[:,:,0]
        require(np.all(incoming[:,:,3]==255) and np.all(incoming[:,:,1]==gray) and np.all(incoming[:,:,2]==gray),
                'Gray8 masks require opaque grayscale PNGs')
        original = pixels(stream)
        changed = np.zeros(original.shape,dtype=bool)
        changed[:height,:width] = original[:height,:width]!=gray
        if not changed.any():
            return document.raw
        blocks = changed.reshape(stream.rows,8,stream.columns,8).any(axis=(1,3))
        selected = np.repeat(np.repeat(blocks,8,axis=0),8,axis=1)
        selected[height:] = False
        selected[:,width:] = False
        desired = original.copy()
        desired[:height,:width] = gray
        raw = rebuild(stream,desired,blocks)
        received = pixels(inspect(raw,depth=8))
        require(np.array_equal(received[~selected],original[~selected]),
                'Reopened grayscale changed unselected pixels or coded padding')
        errors = np.abs(received[selected].astype(np.int16)-desired[selected])
        require(errors.max()<=MAX_ERROR and errors.mean()<=MAX_MEAN,
                'Original CBG2 quantization exceeds the admitted grayscale error')
        return raw
